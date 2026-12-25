"""WSL-13 controller contracts. No live side effects."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from modules.tsw_windows_wsl.acceptance_probes import api_data, cluster
from modules.tsw_windows_wsl.acceptance_windows import ROOT, require_reservation

from modules.tsw_windows_wsl.acceptance import advance, resumed, start
from modules.tsw_windows_wsl.acceptance_audit import SOURCE_IDS, TRACKS, audit, qualify, scenarios


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "result.json"
        self.report = dict(profile="clean", approval="first", run="one", candidate="a"*40, source="b"*40,
                           track="platform", campaign="f"*32, configuration="e"*64,
                           services=["web"], versions={"test": 1}, recovery={"enabled": True},
                           management="c"*40, guide="d"*40, rows=[], pending=None)
        self.lab = Mock()
        self.lab.act.return_value = 0
        self.lab.observe.side_effect = lambda name, run, keys: (0, dict.fromkeys(keys, True), False)
        self.current = dict(host="host", boot="1", session="A")

    def step(self):
        return advance(self.path, self.report, self.lab, self.current)

    def test_resume_never_replays_installation(self):
        self.assertEqual(self.step(), 3)
        self.assertEqual(self.step(), 2)
        self.report = json.loads(self.path.read_bytes())
        self.current["session"] = "B"
        self.assertEqual(self.step(), 3)
        self.report = json.loads(self.path.read_bytes())
        self.current.update(session="C", boot="2")
        self.assertEqual(self.step(), 0)
        self.assertEqual([call.args[0] for call in self.lab.act.call_args_list], list(scenarios("platform")))
        other = dict(self.report, profile="existing", approval="second", run="two")
        self.assertFalse(qualify(self.report, other))
        self.assertIn(other["management"], self.path.with_suffix(".md").read_text(encoding="utf-8"))
        self.assertFalse(qualify(self.report, dict(other, management="e"*40)))
        for revision in (None, other["source"], other["candidate"], "short"):
            self.assertEqual(audit(dict(other, management=revision)), "FAIL")
        legacy = other.copy()
        del legacy["management"]
        self.assertEqual(audit(legacy), "FAIL")
        self.assertFalse(qualify(self.report, dict(other, candidate="different")))
        self.report["rows"][0]["kind"] = "fixture"
        self.assertEqual(audit(self.report), "FAIL")

    def test_only_six_disjoint_complete_runs_in_one_campaign_qualify(self):
        reports = []
        for profile in ("clean", "existing"):
            for track in TRACKS:
                n = len(reports) + 1
                fixture = None if track == "platform" else {
                    key: f"{10*n+i:064x}" for i, key in enumerate(SOURCE_IDS)}
                report = dict(self.report, run=f"{n:032x}", approval=f"{n:064x}", rows=[],
                              profile=profile, track=track, fixture=fixture)
                self.lab.reset_mock()
                for i in range(3):
                    code = advance(self.path, report, self.lab, dict(host="test", session=i, boot=i//2))
                    if code != 3:
                        break
                self.assertEqual(code, 0)
                calls = [call.args[0] for call in self.lab.act.call_args_list]
                self.assertEqual(calls, list(scenarios(track)))
                if fixture:
                    self.assertEqual(calls, ["source_baseline", track])
                reports.append(report)
        self.assertTrue(qualify(*reversed(reports)))
        self.assertFalse(qualify(*reports[:-1]))
        for change in (dict(profile="clean"), dict(track="upgrade"), dict(run=reports[2]["run"]),
                       dict(approval=reports[1]["approval"]), dict(services=["other"]), dict(campaign="e"*32),
                       dict(configuration="a"*64), dict(management="d"*40), dict(rows=reports[-1]["rows"][1:])):
            self.assertFalse(qualify(*reports[:-1], dict(reports[-1], **change)))
        for key in SOURCE_IDS:
            reused = dict(reports[-1]["fixture"], **{key: reports[1]["fixture"][key]})
            self.assertFalse(qualify(*reports[:-1], dict(reports[-1], fixture=reused)))
        reports[-1]["rows"][0]["actual"]["data"] = False
        self.assertFalse(qualify(*reports))

    @patch("modules.tsw_windows_wsl.acceptance.inventory")
    def test_retained_guest_requires_running_registration_and_right_profile(self, inventory):
        cfg = dict(self.report, track="upgrade")
        for installed, running in ((set(), set()), ({"TSW-Ubuntu"}, set()),
                                   ({"TSW-Ubuntu", "Other"}, {"TSW-Ubuntu"})):
            inventory.side_effect = [installed, running]
            with self.assertRaises(ValueError):
                start(cfg, "approval", self.lab)
        self.lab.adapter.assert_not_called()

    def test_failed_or_repaired_observations_stop_execution(self):
        for facts, repaired in [({}, False), ({"readonly": "true"}, False),
                                ({"readonly": True}, True)]:
            self.report["rows"] = []
            self.lab.observe.side_effect = None
            self.lab.observe.return_value = (0, facts, repaired)
            self.assertEqual(self.step(), 1)
            self.assertEqual(audit(self.report), "FAIL")
            self.assertEqual(self.step(), 1)
            self.assertEqual(len(self.report["rows"]), 1)

    def test_exception_message_never_reaches_disk(self):
        self.lab.act.side_effect = RuntimeError("sensitive-example")
        self.assertEqual(self.step(), 2)
        self.assertNotIn("sensitive-example", self.path.read_text())
        self.assertEqual(self.report["rows"][0]["status"], "BLOCKED")

    def test_reboot_needs_new_session_same_host_and_different_boot(self):
        pending = dict(scenario="reboot", before=self.current)
        for changes in (dict(session="B"), dict(boot="2"), dict(host="other", boot="2", session="B")):
            self.assertFalse(resumed(pending, dict(self.current, **changes)))

    @patch("modules.tsw_windows_wsl.acceptance_probes.docker")
    def test_running_task_without_network_fails(self, docker):
        docker.side_effect = ["Ready Active\n" * 3, "web 1/1", "task",
                              '[{"Status":{"State":"running"},"NetworksAttachments":[]}]']
        result = cluster(dict(user="test", replicas=1, services=["web"]))
        self.assertTrue(result["nodes"])
        self.assertTrue(result["replicas"])
        self.assertFalse(result["networks"])

    def bootstrap_cluster(self, tasks, ratio="0/1", name="pulsar_pulsar-manager-bootstrap"):
        services = [f"service{i}" for i in range(18)]
        counts = [3] + [1] * 17
        rows = [f"{service} {n}/{n}" for service, n in zip(services, counts)]
        responses = ["Ready Active\n" * 3, "\n".join([*rows, f"{name} {ratio}"])]
        for n in counts:
            responses.extend(["\n".join(map(str, range(n))),
                              json.dumps([{"Status": {"State": "running"},
                                           "NetworksAttachments": [{}]}] * n)])
        responses.extend(["\n".join(t["ID"] for t in tasks), json.dumps(tasks)])
        with patch("modules.tsw_windows_wsl.acceptance_probes.docker", side_effect=responses):
            return cluster(dict(user="test", replicas=20, services=[*services, name]))

    def test_ac08_completed_bootstrap_with_18_running_services(self):
        success = dict(ID="b", Slot=1, DesiredState="shutdown", CreatedAt="2026-01-01T00:00:00.1Z",
                       Status=dict(State="complete", ContainerStatus=dict(ExitCode=0)))
        failed = dict(success, ID="a", CreatedAt="2026-01-01T00:00:00Z",
                      Status=dict(State="failed", ContainerStatus=dict(ExitCode=1)))
        for history in ([success], [failed, success], [success, failed]):
            self.assertTrue(all(self.bootstrap_cluster(history).values()))
        for history in ([], [failed], [success, dict(failed, CreatedAt="2026-01-02T00:00:00Z")],
                        [success, dict(failed, CreatedAt=success["CreatedAt"])],
                        [success, dict(failed, DesiredState="running")],
                        [dict(success, Status=dict(State="running", ContainerStatus=dict(ExitCode=0)))],
                        [dict(success, Status=dict(State="complete"))]):
            with self.subTest(history=history), self.assertRaises(ValueError):
                self.bootstrap_cluster(history)
        for code in (1, False, "0"):
            with self.subTest(code=code), self.assertRaises(ValueError):
                self.bootstrap_cluster([dict(success, Status=dict(State="complete",
                                                                  ContainerStatus=dict(ExitCode=code)))])
        with self.assertRaises(ValueError):
            self.bootstrap_cluster([success], ratio="1/1")
        with self.assertRaises(ValueError):
            self.bootstrap_cluster([success], name="other_pulsar-manager-bootstrap")

    @patch("modules.tsw_windows_wsl.acceptance_probes.request")
    def test_public_page_is_not_authenticated_evidence(self, request):
        request.return_value = (200, b"")
        self.assertFalse(api_data({"apis": [{}]}))
        request.assert_called_once_with({}, False)

    @patch("modules.tsw_windows_wsl.acceptance_windows.read")
    def test_only_reserved_plan_can_enter_live_mode(self, read):
        launcher = ROOT / "modules/tsw_windows_wsl/resume_acceptance.ps1"
        read.return_value = f'-NoProfile -File "{launcher}" -Plan "lab.json" -Approval approved -ContinueOnly'
        require_reservation("lab.json", "approved")
        with self.assertRaises(ValueError):
            require_reservation("other.json", "approved")
        with self.assertRaises(ValueError):
            require_reservation("lab.json", "changed")
        read.return_value = 'pwsh -Plan "lab.json" -Approval approved -ContinueOnly'
        with self.assertRaises(ValueError):
            require_reservation("lab.json", "approved")
