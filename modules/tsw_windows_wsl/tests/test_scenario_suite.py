"""Fixture-only WSL-12 contracts. No test invokes a real host or an external installer."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from modules.tsw_windows_wsl import scenario_suite as suite
from modules.tsw_windows_wsl import scenario_upgrade as upgrade
from modules.tsw_windows_wsl import scenario_windows as windows
from modules.tsw_windows_wsl.acceptance import advance
from modules.tsw_windows_wsl.acceptance_audit import SCENARIOS
from modules.tsw_windows_wsl.acceptance_windows import WindowsLab


class SuiteTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.config = dict(candidate="a"*40, profile="clean", source="b"*40, user="tswoperator",
                           repository="/home/tswoperator/tsw", disposable_guest=True)
        self.run = "d"*32
        self.report = dict(self.config, run=self.run, approval="approved", rows=[],
                           pending={"scenario": "preview"})

    def test_discovery_matches_controller_without_running_a_command(self):
        out = io.StringIO()
        with patch("sys.argv", ["suite", "--list"]), patch("subprocess.Popen") as popen:
            with redirect_stdout(out):
                self.assertEqual(suite.main(), 0)
            popen.assert_not_called()
        self.assertEqual(json.loads(out.getvalue())["scenarios"], list(SCENARIOS))
        self.assertEqual(set(suite.OBSERVED) | suite.DIRECT, set(SCENARIOS))

    def test_dispatch_all_actions_and_filter_observations(self):
        lab = Mock()
        lab.baseline.return_value = True
        self.assertEqual(suite.dispatch("baseline", lab), {"ready": True})
        lab.act.return_value = {"ok": True, "secret": "not for evidence"}
        for step, name in suite.ACTIONS.items():
            self.assertEqual(suite.dispatch(step, lab), {"ok": True})
            lab.act.assert_called_with(name)
        for name in suite.OBSERVED:
            lab.observe.return_value = dict.fromkeys(SCENARIOS[name], True)
            lab.observe.return_value.update(intervention=False, raw="secret")
            facts = suite.dispatch("observe-" + name, lab)
            self.assertEqual(set(facts), set(SCENARIOS[name]) | {"intervention"})
        with self.assertRaises(suite.Blocked):
            suite.dispatch("repair", lab)

    def test_wrong_profile_run_approval_or_out_of_order_step_is_rejected(self):
        for changed in ({"profile": "existing"}, {"candidate": "x"}, {"run": "e"*32},
                        {"approval": "old"}, {"pending": None}):
            with self.assertRaises(suite.Blocked):
                suite.assert_context("act-conflict", self.run, dict(self.report, **changed),
                                     self.config, "approved")
        with self.assertRaises(suite.Blocked):
            suite.assert_context("act-cleanup", self.run, self.report, self.config, "approved")
        suite.assert_context("baseline", self.run, None, self.config, "approved")

    def test_resume_never_enrolls_session_after_failed_install(self):
        lab = WindowsLab(self.root, self.config, "hash")
        lab.verify = Mock()
        lab.setup = Mock(return_value=4)
        lab.adapter = Mock(return_value=(0, {}))
        self.assertEqual(lab.act("resume", self.run), 4)
        lab.adapter.assert_not_called()
        lab.setup.return_value = 0
        self.assertEqual(lab.act("resume", self.run), 0)
        lab.adapter.assert_called_once_with("Act", "session", self.run)

    def test_blocked_live_action_preserves_failure_without_replay(self):
        self.report["pending"] = None
        lab = Mock()
        lab.act.side_effect = suite.Blocked("private")
        report = self.root / "report.json"
        self.assertEqual(advance(report, self.report, lab, {}), 2)
        self.assertEqual(self.report["rows"][0]["status"], "BLOCKED")
        self.assertNotIn("private", report.read_text())
        self.assertNotEqual(advance(report, self.report, lab, {}), 0)
        lab.act.assert_called_once()

    @patch.object(windows, "checked")
    def test_cleanup_rechecks_owner_before_unregister(self, checked):
        lab = Mock(cfg={"remove_disposable_guest": True})
        lab.owned.side_effect = [None, suite.Blocked("replaced")]
        lab.session = ["session"]
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.cleanup(lab)
        checked.assert_called_once_with(["session", "-Remove"])

    @patch.object(windows, "inventory", return_value={"Other"})
    @patch.object(windows, "checked")
    def test_cleanup_targets_only_named_lab_after_consent(self, checked, _inventory):
        lab = Mock(cfg={}, session=["session"])
        with self.assertRaises(suite.Blocked):
            windows.ScenarioLab.cleanup(lab)
        checked.assert_not_called()
        lab.cfg["remove_disposable_guest"] = True
        self.assertTrue(windows.ScenarioLab.cleanup(lab)["ok"])
        checked.assert_called_with(["wsl.exe", "--unregister", "TSW-Ubuntu"])

    @patch("subprocess.Popen")
    def test_interruption_requires_new_checkpoint_and_failed_process(self, popen):
        process = popen.return_value.__enter__.return_value
        process.poll.side_effect = [None, None, 1]
        process.wait.return_value = 1
        stop = Mock()
        self.assertTrue(windows.interrupt_at(["fixture"], lambda: True, stop))
        stop.assert_called_once()
        process.poll.side_effect = [0, 0]
        self.assertFalse(windows.interrupt_at(["fixture"], lambda: True, stop))
        stop.assert_called_once()

    def test_diagnose_requires_real_nonempty_unchanged_results(self):
        lab = Mock(setup=["fixture"], checkpoint=self.root / "install")
        lab.checkpoint.write_bytes(b"one")
        with patch.object(windows, "read", return_value='{"AccessStatus":"skipped","Access":{}}'):
            self.assertFalse(windows.ScenarioLab.diagnose(lab)["diagnosed"])
        lab.snapshot.side_effect = [{"v": 1}, {"v": 2}]
        with patch.object(windows, "read", return_value='{"AccessStatus":"probed","Access":{"a":1},"Findings":[]}'):
            self.assertFalse(windows.ScenarioLab.diagnose(lab)["readonly"])

    @patch.object(upgrade, "command")
    def test_unsupported_update_stops_before_apply(self, command):
        command.return_value.returncode = 3
        paths = {key: "/home/tswoperator/" + key for key in
                 ("installation", "overrides", "selection", "journal", "active")}
        self.config["upgrades"] = dict(upgrade=paths, recover_upgrade={"installation": "other"})
        lab = Mock(cfg=self.config, setup=["setup"])
        lab.guest.return_value = self.config["source"]
        with self.assertRaises(suite.Blocked):
            upgrade.exercise(lab, "upgrade")
        command.assert_called_once()
        self.assertNotIn("-ApplyUpdate", command.call_args.args[0])
        self.assertIn("-ApproveRelayInspection", command.call_args.args[0])

    def test_no_op_needs_structured_evidence(self):
        self.assertFalse(upgrade.no_op("no_op"))
        self.assertTrue(upgrade.no_op('{"status":"no_op"}\ncompleted'))
