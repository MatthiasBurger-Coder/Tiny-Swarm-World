"""Reproduce the Windows started / Linux absent handoff without invoking WSL."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from modules.tsw_windows_wsl import scenario_resume as resume
from modules.tsw_windows_wsl import scenario_windows as windows
from modules.tsw_windows_wsl.acceptance_windows import WindowsLab
from modules.tsw_windows_wsl.scenario_suite import Blocked


class ResumeTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        folder = root / ("b" * 32)
        folder.mkdir()
        self.cfg = dict(candidate="a"*40, track="platform", user="tswoperator",
                        repository="/home/tswoperator/tsw", disposable_guest=True,
                        portainer_auth="internal-test", guest_prerequisites="operator", resume_pre_intent=True)
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(root)))
        self.enterContext(patch.object(windows, "product_root", return_value=root))
        self.lab = windows.ScenarioLab(self.cfg, folder, root / "plan.json", "pin")
        self.lab.state.mkdir(parents=True)
        self.lab.put("registration", "registration")
        self.lab.owned = Mock()
        self.context = self.enterContext(patch.object(resume, "approved_context",
                                                      return_value=(self.cfg, "pin", folder)))
        self.probe = self.enterContext(patch.object(resume, "read"))
        self.session = self.enterContext(patch.object(windows, "checked"))
        self.setup = self.enterContext(patch.object(resume, "command", side_effect=self.invoke))
        self.write("prepare", "returned")
        self.write("install", "started")
        self.failure = None

    def test_platform_recovery_requires_matching_preview_and_enrollment(self):
        self.cfg["platform_service_recovery"] = True
        preview = dict(Controller=self.cfg["candidate"], Revision=self.cfg["candidate"],
                       Installation=self.cfg["repository"], Helper=self.cfg["repository"],
                       Digest="A"*64, Enrolled=False, ServiceRecoveryEligible=True, Distro=windows.GUEST)
        with patch.object(windows, "read", side_effect=[json.dumps(preview), json.dumps(dict(preview, Enrolled=True))]):
            self.lab.enroll_session()
        self.assertEqual(self.session.call_args.args[0][-3:], ["-LinkDigest", "A"*64, "-ApproveServiceRecovery"])
        self.session.reset_mock()
        with patch.object(windows, "read", side_effect=[json.dumps(preview), json.dumps(dict(preview, Enrolled=True, Digest="B"*64))]):
            with self.assertRaises(Blocked):
                self.lab.enroll_session()
        self.session.assert_not_called()

    def test_waits_for_current_task_after_stale_service_success(self):
        self.lab.put("service-pin", "A"*64)
        self.lab.plan.with_suffix(".report.json").write_text('{"pending":{"started":"2026-01-01T00:00:00Z"}}')
        status = "Session task status: Running\nLast session check reported services-verified."
        with patch.object(windows, "read", side_effect=[status, "", status, "services-verified"]) as reader, \
                patch.object(windows.time, "sleep") as pause:
            self.lab.await_session()
        pause.assert_called_once_with(5)
        self.assertIn("LastRunTime", reader.call_args.args[0][-1])

    def test_terminal_failure_does_not_spend_the_readiness_deadline(self):
        self.lab.put("service-pin", "A"*64)
        self.lab.plan.with_suffix(".report.json").write_text('{"pending":{"started":"2026-01-01T00:00:00Z"}}')
        for result in ("nodes-failed", "services-failed"):
            status = f"Session task status: Running\nLast session check reported {result}."
            with patch.object(windows, "read", side_effect=[status, result]), patch.object(windows.time, "sleep") as pause:
                with self.assertRaisesRegex(RuntimeError, result):
                    self.lab.await_session()
                pause.assert_not_called()

    def write(self, stage, phase, **changes):
        row = dict(Version=1, Distro="TSW-Ubuntu", Registration="registration", LinuxUser="tswoperator",
                   Repository=self.cfg["repository"], Revision=self.cfg["candidate"], Stage=stage, Phase=phase)
        row.update(changes)
        (self.lab.state / f"TSW-Ubuntu.{stage}.json").write_bytes(json.dumps(row, separators=(",", ":")).encode())

    def invoke(self, args, **options):
        self.assertTrue(options["interactive"])
        self.assertEqual(options["cwd"], Path(self.lab.setup_script).parent)
        if args[-1] == self.failure:
            return Mock(returncode=130)
        if args[-1] in ("-Install", "-Resume"):
            self.write("install", "returned")
        return Mock(returncode=0)

    def switches(self):
        return [call.args[0][-1] for call in self.setup.call_args_list]

    def test_absence_requires_separate_preview_install_and_resume(self):
        self.probe.side_effect = ["absent", "absent", "absent", "committed", "committed"]
        self.assertTrue(self.lab.act("resume")["ok"])
        self.assertEqual(self.switches(), ["-PrepareLinux", "-PreviewLinux", "-Install", "-Resume"])
        self.assertEqual(self.lab.get("resume-initial"), "absent")
        self.assertEqual(self.lab.get("resume-Install"), 0)
        self.assertEqual(self.lab.get("resume-verified"), "committed")
        self.session.assert_called_once()
        self.assertEqual(self.probe.call_args.args[0][1:7],
                         ["-d", "TSW-Ubuntu", "-u", "tswoperator", "--cd", self.cfg["repository"]])

    def test_committed_only_resumes(self):
        self.probe.return_value = "committed"
        self.lab.act("resume")
        self.assertEqual(self.switches(), ["-Resume"])
        self.session.assert_called_once()

    def test_unknown_pending_or_failed_probe_cannot_install(self):
        for state in ("unknown", "", "recover", "complete-marker", RuntimeError("unavailable")):
            with self.subTest(state=state):
                self.probe.side_effect = [state]
                with self.assertRaises((Blocked, RuntimeError)):
                    self.lab.act("resume")
                (self.lab.folder / "resume-initial").unlink(missing_ok=True)
        self.setup.assert_not_called()
        self.session.assert_not_called()

    def test_drift_after_prepare_prevents_preview(self):
        self.probe.side_effect = ["absent", "committed"]
        with self.assertRaises(Blocked):
            self.lab.act("resume")
        self.assertEqual(self.switches(), ["-PrepareLinux"])
        self.session.assert_not_called()

    def test_drift_after_preview_prevents_install(self):
        self.probe.side_effect = ["absent", "absent", "recover"]
        with self.assertRaises(Blocked):
            self.lab.act("resume")
        self.assertEqual(self.switches(), ["-PrepareLinux", "-PreviewLinux"])
        self.session.assert_not_called()

    def test_cancelled_preparation_stops_before_preview(self):
        self.failure = "-PrepareLinux"
        self.probe.return_value = "absent"
        with self.assertRaises(Blocked):
            self.lab.act("resume")
        self.assertEqual(self.switches(), ["-PrepareLinux"])
        self.session.assert_not_called()

    def test_cancelled_install_is_not_replayed(self):
        self.probe.return_value = "absent"
        self.failure = "-Install"
        with self.assertRaises(Blocked):
            self.lab.act("resume")
        self.assertEqual(self.lab.get("resume-Install"), 130)
        with self.assertRaises(FileExistsError):
            self.lab.act("resume")
        self.assertEqual(self.switches(), ["-PrepareLinux", "-PreviewLinux", "-Install"])
        self.session.assert_not_called()

    def test_failed_preview_or_resume_stops_session(self):
        for state, switch in (("absent", "-PreviewLinux"), ("committed", "-Resume")):
            self.failure = switch
            self.probe.return_value = state
            with self.assertRaises(Blocked):
                self.lab.act("resume")
            (self.lab.folder / "resume-initial").unlink()
        self.assertEqual(self.switches(), ["-PrepareLinux", "-PreviewLinux", "-Resume"])
        self.session.assert_not_called()

    def test_uncommitted_install_cannot_proceed(self):
        self.probe.side_effect = ["absent", "absent", "absent", "recover"]
        with self.assertRaises(Blocked):
            self.lab.act("resume")
        self.assertEqual(self.switches(), ["-PrepareLinux", "-PreviewLinux", "-Install"])
        self.session.assert_not_called()

    def test_mismatch_and_changed_plan_rejected_before_probe(self):
        for key in ("Registration", "Repository", "LinuxUser", "Revision", "Version"):
            self.write("install", "started", **{key: "changed"})
            with self.assertRaises(Blocked):
                self.lab.act("resume")
        self.write("install", "started")
        self.write("prepare", "started")
        with self.assertRaises(Blocked):
            self.lab.act("resume")
        self.write("prepare", "returned")
        self.context.return_value = (self.cfg, "changed", self.lab.folder)
        with self.assertRaises(Blocked):
            self.lab.act("resume")
        self.probe.assert_not_called()
        self.setup.assert_not_called()

    def test_controller_delegates_only_the_claimed_action(self):
        lab = WindowsLab(self.lab.plan, self.cfg, "pin")
        lab.verify = Mock()
        lab.setup = Mock()
        lab.adapter = Mock(return_value=(2, {}))
        self.assertEqual(lab.act("resume", self.lab.folder.name), 2)
        lab.adapter.assert_called_once_with("Act", "session", self.lab.folder.name)
        lab.setup.assert_not_called()
