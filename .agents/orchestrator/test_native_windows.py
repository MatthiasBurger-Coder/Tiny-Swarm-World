import json
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock, patch

import native_windows as adapter
from targets import Binding, Denied, Observation, Target


class WindowsTests(unittest.TestCase):
    def setUp(self):
        self.payload = dict(result="Passed", total=2, passed=2, failed=0, skipped=0)
        self.port = Mock()
        self.port.approved.return_value = Binding("fixture")
        self.port.observe.return_value = Observation(
            Target.WINDOWS, Binding("fixture"), frozenset({"powershell", "git", "pester5"}),
            local=True,
        )
        self.sha = "a" * 40

    def execute(self):
        return adapter.run(Path.cwd(), self.sha, self.port, authorized=True,
                           fresh_installation=self.sha, preflight=True)

    @patch("native_windows.sys.platform", "win32")
    @patch("native_windows.clean_checkout")
    @patch("native_windows._call")
    def test_native_contract_and_preflight(self, call, checkout):
        call.side_effect = [CompletedProcess([], 0), CompletedProcess([], 0, json.dumps(self.payload))]
        report = self.execute()
        self.assertTrue(report.verified)
        self.assertEqual((report.target, report.guest), (Target.WINDOWS, "PENDING"))
        self.assertEqual((report.total, report.passed, report.skipped), (2, 2, 0))
        self.assertEqual(call.call_args_list[0].args[1][-1], "-Preflight")
        self.assertIn("Invoke-Pester", call.call_args_list[1].args[1][-1])
        checkout.assert_called_with(Path.cwd(), self.sha)

    @patch("native_windows.sys.platform", "win32")
    @patch("native_windows._call", return_value=CompletedProcess([], 3))
    def test_observe_requires_pester_and_machine_identity(self, call):
        import hashlib
        import sys
        from unittest.mock import MagicMock

        registry = MagicMock()
        registry.QueryValueEx.return_value = (" Fixture ", 1)
        with patch.dict(sys.modules, {"winreg": registry}), patch("native_windows.shutil.which"):
            observation = adapter.LocalWindows(Path("record")).observe(Target.WINDOWS)
        self.assertEqual(observation.binding.identity, hashlib.sha256(b"fixture").hexdigest())
        self.assertNotIn("pester5", observation.capabilities)

    def test_zero_skipped_or_inconsistent_totals(self):
        for changed in (dict(total=0, passed=0), dict(skipped=1, passed=1), dict(failed=1),
                        dict(total=3), dict(result="Failed")):
            report = adapter.evaluate(self.sha, 0, json.dumps(self.payload | changed), None)
            self.assertFalse(report.verified)
        self.assertFalse(adapter.evaluate(self.sha, 1, json.dumps(self.payload), None).verified)
        with self.assertRaises(Denied):
            adapter.evaluate(self.sha, 0, "private output", None)

    @patch("native_windows.sys.platform", "win32")
    @patch("native_windows.clean_checkout")
    @patch("native_windows._call")
    def test_preflight_failure_and_drift(self, call, checkout):
        call.return_value = CompletedProcess([], 1)
        self.assertFalse(self.execute().verified)
        checkout.side_effect = Denied("DIRTY_CHECKOUT")
        with self.assertRaises(Denied):
            self.execute()
        call.assert_called_once()

    @patch("native_windows.sys.platform", "linux")
    @patch("native_windows._call")
    def test_wrong_platform_or_stale_deployment(self, call):
        with self.assertRaisesRegex(Denied, "NATIVE_WINDOWS"):
            self.execute()
        with self.assertRaisesRegex(Denied, "FRESH"):
            adapter.run(Path.cwd(), self.sha, self.port, authorized=True, fresh_installation="other")
        call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
