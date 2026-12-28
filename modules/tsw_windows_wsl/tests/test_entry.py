import io
import json
import os
import unittest
from contextlib import redirect_stderr
from unittest.mock import Mock, patch

from modules.tsw_windows_wsl import __main__ as entry, experimental as exp


class BindingGuardTests(unittest.TestCase):
    def test_missing_binding_stops_check_setup_and_recovery_before_windows_or_cli(self):
        detector = Mock()
        detector.detect.return_value.environment = exp.HostEnvironmentKind.WSL2
        detector.detect.return_value.remediation = ()
        live = ["--live", "--approve-live"]
        with (
            patch.dict(os.environ, {"WSL_DISTRO_NAME": "private-guest"}, clear=True),
            patch.object(exp, "build_host_environment_detector", return_value=detector),
            patch.object(exp, "stdio_ready") as windows,
            patch.object(exp, "cli") as cli,
        ):
            for args in (["--check"], live, [*live, "--recover"]):
                with self.subTest(args=args), redirect_stderr(io.StringIO()) as output:
                    with self.assertRaises(SystemExit) as stop:
                        entry.main(args)
                    self.assertEqual(stop.exception.code, 1)
                    event = json.loads(output.getvalue())
                    self.assertEqual(event["operation"], "verify")
                    self.assertEqual(event["reason"], "bridge_unverified")
                    self.assertNotIn("private-guest", output.getvalue())
                    self.assertNotIn("TSW_HOST_BINDINGS_PATH", output.getvalue())
            windows.assert_not_called()
            cli.assert_not_called()


class EntryTests(unittest.TestCase):
    def setUp(self):
        self.output = io.StringIO()
        self.enterContext(redirect_stderr(self.output))
        detector = Mock()
        self.report = detector.detect.return_value
        self.report.environment = exp.HostEnvironmentKind.WSL2
        self.report.remediation = ()
        self.enterContext(patch.object(exp, "build_host_environment_detector", return_value=detector))
        self.inspect = self.enterContext(patch.object(exp, "inspect_bridge", return_value=True))
        self.cli = self.enterContext(patch.object(exp, "cli"))
        self.enterContext(patch.object(exp, "setup_credentials"))

    def events(self):
        return [json.loads(line) for line in self.output.getvalue().splitlines()]

    def test_foreign_package_blocks_wrapper_check_setup_and_recovery(self):
        with (
            patch.dict(os.environ, TSW_REPOSITORY_ROOT="/home/operator/Tiny Swarm World"),
            patch.object(entry.workspace, "find_spec", return_value=Mock(origin="/foreign/__init__.py")),
        ):
            live = ["--live", "--approve-live"]
            for args in (["--check"], live, [*live, "--recover"]):
                with self.assertRaisesRegex(ValueError, "Unexpected package origin"):
                    entry.main(args)
        self.inspect.assert_not_called()
        self.cli.assert_not_called()

    def test_only_read_only_check_echoes_wrapper_challenge(self):
        challenge = "a" * 32
        with patch.dict(os.environ, TSW_WSL_CHECK_ID=challenge):
            entry.main(["--check"])
            entry.main(["--live", "--approve-live"])
        self.assertEqual(self.events()[0]["check_id"], challenge)
        self.assertNotEqual(self.events()[1]["check_id"], challenge)

    def test_check_is_read_only(self):
        entry.main(["--check"])
        self.cli.assert_not_called()
        self.assertEqual(self.events()[0]["reason"], "bridge_verified")
        self.inspect.assert_called_once_with()

    def test_live_and_recovery_recheck_actual_host_and_report_drift(self):
        def setup(command):
            service = exp.setup_host_factory.get()(exp.LiveConsent(True, confirmed=True))
            self.assertTrue(service.prepare().succeeded)
            self.assertFalse(service.verify().succeeded)

        self.cli.side_effect = setup
        self.inspect.side_effect = [True, True, False] * 2
        for recover in ([], ["--recover"]):
            entry.main(["--live", "--approve-live", *recover])
            before, prepare, verify = self.events()[-3:]
            self.assertEqual([before["operation"], prepare["operation"], verify["operation"]],
                             ["verify", "prepare", "verify"])
            self.assertEqual(prepare["check_id"], verify["check_id"])
            self.assertEqual(verify["reason"], "bridge_unverified")
            self.assertEqual(verify["status"], "BLOCKED")
            self.assertIsNone(exp.setup_host_factory.get())

    def test_unsupported_host_or_failed_detection_stops_before_setup(self):
        self.report.environment = exp.HostEnvironmentKind.NATIVE_LINUX
        with self.assertRaises(SystemExit):
            entry.main(["--live", "--approve-live"])
        self.assertEqual(self.events()[0]["reason"], "unsupported_host")
        with patch.object(exp.build_host_environment_detector.return_value, "detect",
                          side_effect=OSError("private detail")), self.assertRaises(SystemExit):
            entry.main(["--live", "--approve-live", "--recover"])
        self.assertEqual(self.events()[1]["reason"], "dispatch_error")
        self.assertNotIn("private detail", self.output.getvalue())
        self.inspect.assert_not_called()
        self.cli.assert_not_called()

    def test_missing_consent_and_invalid_combinations(self):
        for args in ([], ["--recover"], ["--live"], ["--check", "--live", "--approve-live"]):
            with self.assertRaises(SystemExit):
                entry.main(args)
        self.assertFalse(exp.experimental_host(exp.LiveConsent(False)).prepare().succeeded)
        self.assertEqual(self.events()[0]["reason"], "live_consent_missing")
        self.inspect.assert_not_called()
        self.cli.assert_not_called()

    def test_unverified_bridge_blocks_new_and_retained_intents(self):
        self.inspect.return_value = False
        for recover in ([], ["--recover"]):
            with self.assertRaises(SystemExit) as stop:
                entry.main(["--live", "--approve-live", *recover])
            self.assertEqual(stop.exception.code, 1)
            self.assertEqual(self.events()[-1]["reason"], "bridge_unverified")
        self.cli.assert_not_called()
