import os
from pathlib import Path
import unittest
from unittest.mock import call, patch

from modules.tsw_windows_wsl import stages


class QualificationTests(unittest.TestCase):
    def test_revision_and_binding_must_match_before_sudo(self):
        root = Path.cwd()
        binding = root / ".tiny-swarm-world/wsl-host-binding"
        with (
            patch.dict(os.environ, WSL_DISTRO_NAME="Guest", TSW_HOST_BINDINGS_PATH="/other"),
            patch.object(Path, "read_text", return_value="microsoft-standard-WSL2"),
            patch.object(stages.workspace, "verify_checkout") as checkout,
            patch.object(stages.binding, "verify") as verify,
            patch.object(stages.sys.stdin, "isatty", return_value=True),
            patch.object(stages, "run") as run,
        ):
            with self.assertRaisesRegex(ValueError, "Unexpected binding"):
                stages.main("PrepareLinux", "pin")
            checkout.assert_called_once_with(root, "pin")
            verify.assert_not_called()
            os.environ["TSW_HOST_BINDINGS_PATH"] = str(binding / "host-bindings.json")
            verify.side_effect = ValueError("Bridge target changed")
            with self.assertRaisesRegex(ValueError, "Bridge target changed"):
                stages.main("Install", "pin")
            verify.assert_called_once_with(binding, "Guest")
            checkout.side_effect = stages.workspace.WorkspaceError("revision mismatch")
            with self.assertRaisesRegex(ValueError, "revision mismatch"):
                stages.main("PreviewLinux", "pin")
            run.assert_not_called()


class StageTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, WSL_DISTRO_NAME="Guest"))
        self.enterContext(patch.object(stages.sys.stdin, "isatty", return_value=True))
        self.qualify = self.enterContext(patch.object(stages, "qualify"))
        self.packages = self.enterContext(patch.object(stages.workspace, "verify_packages"))
        self.execute = self.enterContext(patch.object(stages.subprocess, "run"))
        self.execute.return_value.returncode = 0
        self.answer = self.enterContext(patch("builtins.input", return_value="yes"))
        self.enterContext(patch("builtins.print"))
        self.state = self.enterContext(patch.object(stages, "installation_state", return_value=("absent", None)))
        self.pin = "a" * 40

    def commands(self):
        return [item.args[0] for item in self.execute.call_args_list]

    def test_preparation_preserves_linux_prompts_and_does_not_deploy(self):
        for mode, flags in (("PreviewLinux", ("--dry-run",)), ("PrepareLinux", ())):
            self.execute.reset_mock()
            stages.main(mode, self.pin)
            self.assertEqual(self.commands(), [
                ("/usr/bin/sudo", "-v"), (stages.PREPARE, *flags, "--service-profile", "service-access"),
            ])
            self.assertEqual(self.execute.call_args.kwargs, {"check": False})
        self.answer.assert_not_called()

    def test_install_and_rerun_repeat_preview_consent_and_revision_check(self):
        self.state.side_effect = [("absent", None), ("absent", None), ("committed", None)] * 2
        for _ in range(2):
            stages.main("Install", self.pin)
        self.assertEqual(self.commands(), [
            ("/usr/bin/sudo", "-v"),
            ("./install.sh", "--preflight", "--service-profile", "service-access"),
            ("./install.sh", "--dry-run", "--service-profile", "service-access"),
            ("/usr/bin/sudo", "-v"),
            (*stages.ENTRY, "--live", "--approve-live"),
        ] * 2)
        self.assertEqual(self.qualify.call_args_list, [call(self.pin)] * 4)
        self.assertEqual(self.answer.call_count, 2)
        self.assertEqual(self.packages.call_count, 2)

    def test_refusal_or_changed_checkout_blocks_live(self):
        self.answer.return_value = "no"
        with self.assertRaises(SystemExit) as stopped:
            stages.main("Install", self.pin)
        self.assertEqual(stopped.exception.code, 130)
        self.answer.return_value = "yes"
        self.qualify.side_effect = [None, stages.workspace.WorkspaceError("changed")]
        with self.assertRaises(stages.workspace.WorkspaceError):
            stages.main("Install", self.pin)
        self.assertFalse(any("--live" in command for command in self.commands()))

    def test_each_failure_stops_immediately_with_linux_status(self):
        for index in range(5):
            self.execute.reset_mock()
            self.execute.side_effect = [
                stages.subprocess.CompletedProcess([], code) for code in [0] * index + [37]
            ]
            with self.assertRaises(SystemExit) as stopped:
                stages.main("Install", self.pin)
            self.assertEqual(stopped.exception.code, 37)
            self.assertEqual(self.execute.call_count, index + 1)

    def test_committed_guest_never_replays_even_after_interrupted_wrapper(self):
        self.state.return_value = ("committed", object())
        for mode in ("Install", "Resume", "Repair"):
            stages.main(mode, self.pin)
        self.execute.assert_not_called()
        self.answer.assert_not_called()

    def test_missing_or_changed_intent_cannot_authorize_recovery(self):
        for mode in ("Resume", "Repair"):
            with self.assertRaises(SystemExit):
                stages.main(mode, self.pin)
        self.execute.assert_not_called()
        self.state.side_effect = [("absent", None), ("committed", object())]
        with self.assertRaises(SystemExit):
            stages.main("Install", self.pin)
        self.assertFalse(any("--live" in cmd for cmd in self.commands()))

    def test_repair_rechecks_preview_and_requires_explicit_consent(self):
        from types import SimpleNamespace
        pending = ("recover", SimpleNamespace(stage="completed", pending_action=None))
        self.state.return_value = pending
        for mode in ("Resume", "Repair"):
            with self.assertRaises(SystemExit):
                stages.main(mode, self.pin)
        self.execute.assert_not_called()
        self.answer.return_value = "recover"
        self.state.side_effect = [pending, ("committed", object())]
        with self.assertRaises(SystemExit):
            stages.main("Repair", self.pin)
        self.assertEqual(self.commands(), [("/usr/bin/sudo", "-v")])
        self.state.side_effect = [pending, pending, ("committed", object())]
        stages.main("Repair", self.pin)
        self.assertEqual(self.commands()[-1], (*stages.ENTRY, "--live", "--approve-live", "--recover"))

    def test_successful_process_without_commit_is_incomplete(self):
        with self.assertRaisesRegex(SystemExit, "commitment unverified"):
            stages.main("Install", self.pin)
