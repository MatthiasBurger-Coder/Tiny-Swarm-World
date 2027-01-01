import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call, patch

from modules.tsw_windows_wsl import guest_node, stages


class QualificationTests(unittest.TestCase):
    def test_guest_node_rejects_bad_download_and_preserves_existing_binary(self):
        with (TemporaryDirectory() as temp, patch.object(guest_node.workspace, "operator_home", return_value=Path(temp)),
              patch.object(guest_node.workspace, "directory"), patch.object(Path, "is_file", return_value=False),
              patch("builtins.input", return_value="yes"), patch.object(guest_node, "urlopen") as download):
            response = download.return_value.__enter__.return_value
            response.geturl.return_value = guest_node.URL
            response.read.return_value = b"wrong"
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                guest_node.ensure_node()
            binary = Path(temp) / ".local/bin/node"
            self.assertFalse(binary.exists())
            binary.write_bytes(b"existing")
            guest_node.ensure_node()
            self.assertEqual(binary.read_bytes(), b"existing")
            download.assert_called_once()

    def test_private_inputs_are_created_once_and_never_echoed(self):
        from modules.tsw_windows_wsl import setup_credentials as credentials

        with (TemporaryDirectory() as temp, patch.object(Path, "cwd", return_value=Path(temp)),
              patch.object(credentials.workspace, "directory"), patch("builtins.input", return_value="yes"),
              patch.object(credentials.getpass, "getpass", return_value="fixture #1") as prompt,
              patch.object(credentials, "installer_exports"), patch("builtins.print") as output):
            root = Path(temp) / ".tiny-swarm-world"
            root.mkdir()
            credentials.prepare_guided_credentials()
            path = root / "local/live-installation.env"
            before = path.read_bytes()
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            credentials.prepare_guided_credentials()
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(prompt.call_count, 6)
            output.assert_not_called()
            path.chmod(0o644)
            with self.assertRaisesRegex(ValueError, "permissions"):
                credentials.prepare_guided_credentials()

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


class RenewalTests(unittest.TestCase):
    def test_refresh_is_bounded_noninteractive_and_stops_on_denial_or_timeout(self):
        for failure in (Mock(returncode=1), stages.subprocess.TimeoutExpired("sudo", 10), OSError()):
            stop = Mock()
            stop.wait.side_effect = [False, False]
            with (patch.object(stages.subprocess, "run", side_effect=[Mock(returncode=0), failure]) as execute,
                  patch("builtins.print") as warning):
                stages._renew_sudo(stop)
            self.assertEqual(stop.wait.call_args_list, [call(120), call(120)])
            self.assertEqual(execute.call_args_list, [call(
                ("/usr/bin/sudo", "-n", "-v"), check=False, timeout=10,
                stdin=stages.subprocess.DEVNULL, stdout=stages.subprocess.DEVNULL,
                stderr=stages.subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin", "LANG": "C"},
            )] * 2)
            warning.assert_called_once()

    def test_child_failure_and_interrupt_stop_renewal_without_changing_outcome(self):
        for failure in (SystemExit(37), KeyboardInterrupt()):
            with (patch.object(stages.threading, "Thread") as thread,
                  patch.object(stages, "run", side_effect=failure)):
                with self.assertRaises(type(failure)) as caught:
                    stages._run_live()
                self.assertIs(caught.exception, failure)
                self.assertTrue(thread.call_args.kwargs["args"][0].is_set())
                thread.return_value.join.assert_called_once_with()


class StageTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, WSL_DISTRO_NAME="Guest"))
        self.enterContext(patch.object(stages.sys.stdin, "isatty", return_value=True))
        self.qualify = self.enterContext(patch.object(stages, "qualify"))
        self.packages = self.enterContext(patch.object(stages.workspace, "verify_packages"))
        self.worker = self.enterContext(patch.object(stages.threading, "Thread"))
        self.execute = self.enterContext(patch.object(stages.subprocess, "run"))
        self.execute.return_value.returncode = 0
        self.answer = self.enterContext(patch("builtins.input", return_value="yes"))
        self.enterContext(patch("builtins.print"))
        self.state = self.enterContext(patch.object(stages, "installation_state", return_value=("absent", None)))
        self.pin = "a" * 40

    def commands(self):
        return [item.args[0] for item in self.execute.call_args_list]

    def test_guest_wait_only_retries_missing_assets_and_never_uses_installer(self):
        with patch.object(stages, "pending_guest_asset", side_effect=["Linux Node", None]) as asset:
            with self.assertRaises(SystemExit) as pending:
                stages.main("GuestPrerequisites", self.pin)
            self.assertEqual(pending.exception.code, 20)
            stages.main("GuestPrerequisites", self.pin)
            self.qualify.side_effect = ValueError("changed checkout")
            with self.assertRaises(ValueError):
                stages.main("GuestPrerequisites", self.pin)
            self.assertEqual(asset.call_count, 2)
        self.execute.assert_not_called()
        self.packages.assert_not_called()
        self.answer.assert_not_called()

    def test_guest_assets_reject_linked_configuration_and_inaccessible_image(self):
        with (patch.object(stages.workspace, "operator_home", return_value=Path("/home/test")),
              patch.object(stages.workspace, "directory"), patch.object(Path, "is_file", return_value=True),
              patch.object(stages.os, "access", return_value=True), patch.object(stages.shutil, "which", return_value="tool"),
              patch.object(Path, "exists", return_value=True), patch.object(Path, "lstat") as metadata):
            metadata.return_value = Mock(st_mode=0o120777)
            with self.assertRaises(stages.workspace.WorkspaceError):
                stages.pending_guest_asset()
            self.execute.assert_not_called()
            metadata.return_value = Mock(st_mode=0o100600, st_uid=os.geteuid(), st_nlink=1, st_size=16)
            self.execute.return_value.returncode = 20
            with self.assertRaises(SystemExit) as failure:
                stages.pending_guest_asset()
            self.assertEqual(failure.exception.code, 1)
            self.execute.return_value.returncode = 0
            self.assertIsNone(stages.pending_guest_asset())

    def test_provisioning_validates_without_terminal_or_live_dispatch(self):
        with (patch.object(stages.sys.stdin, "isatty", return_value=False),
              patch("modules.tsw_windows_wsl.setup_credentials.installer_exports") as resolve):
            stages.main("ValidateConfiguration", self.pin)
            self.qualify.assert_called_once_with(self.pin)
            self.packages.assert_called_once_with()
            resolve.assert_called_once_with()
            resolve.side_effect = SystemExit(1)
            with self.assertRaises(SystemExit):
                stages.main("ValidateConfiguration", self.pin)
        self.worker.assert_not_called()
        self.execute.assert_not_called()
        self.answer.assert_not_called()

    def test_preparation_preserves_linux_prompts_and_does_not_deploy(self):
        for mode, flags in (("PreviewLinux", ("--dry-run",)), ("PrepareLinux", ())):
            self.execute.reset_mock()
            stages.main(mode, self.pin)
            self.assertEqual(self.commands(), [
                ("/usr/bin/sudo", "-v"), (stages.PREPARE, *flags, "--service-profile", "service-access"),
            ])
            env = {**os.environ, "TSW_WSL_PREPARATION": "1"}
            if mode == "PreviewLinux":
                env["TSW_GUIDED_PREPARATION_PREVIEW"] = "1"
            self.assertEqual(self.execute.call_args.kwargs, {"check": False, "env": env})
        self.answer.assert_not_called()
        self.worker.assert_not_called()

    def test_only_guided_preview_recognizes_pending_prerequisites(self):
        for mode, code in (("PreviewLinux", 20), ("PreviewLinux", 2), ("PrepareLinux", 20)):
            self.execute.side_effect = [Mock(returncode=0), Mock(returncode=code)]
            if mode == "PreviewLinux" and code == 20:
                stages.main(mode, self.pin)
            else:
                with self.assertRaises(SystemExit) as stopped:
                    stages.main(mode, self.pin)
                self.assertEqual(stopped.exception.code, code)
        self.answer.assert_not_called()
        self.worker.assert_not_called()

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
        self.assertEqual(self.worker.return_value.join.call_count, 2)

    def test_guided_commit_survives_interrupted_wrapper_without_redeployment(self):
        self.state.side_effect = [("absent", None), ("absent", None), ("committed", None), ("committed", None)]
        with (patch("modules.tsw_windows_wsl.guest_assets.ensure") as assets,
              patch("modules.tsw_windows_wsl.setup_credentials.prepare_guided_credentials") as credentials):
            stages.main("GuidedInstall", self.pin)
            stages.main("GuidedInstall", self.pin)
        assets.assert_called_once()
        credentials.assert_called_once()
        self.assertEqual(self.commands().count((*stages.ENTRY, "--live", "--approve-live")), 1)
        self.answer.assert_called_once()

    def test_guest_asset_drift_stops_before_credentials(self):
        self.state.side_effect = [("absent", None), ("committed", None)]
        with (patch("modules.tsw_windows_wsl.guest_assets.ensure", side_effect=lambda check: check()),
              patch("modules.tsw_windows_wsl.setup_credentials.prepare_guided_credentials") as credentials,
              self.assertRaisesRegex(SystemExit, "Installation changed")):
            stages.main("GuidedInstall", self.pin)
        credentials.assert_not_called()
        self.execute.assert_not_called()

    def test_guided_recovery_needs_separate_consent(self):
        self.state.return_value = ("recover", Mock(stage="deploy", pending_action="resume"))
        with self.assertRaises(SystemExit) as stopped:
            stages.main("GuidedInstall", self.pin)
        self.assertEqual(stopped.exception.code, 130)
        self.execute.assert_not_called()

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
        self.worker.assert_not_called()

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
        self.worker.assert_not_called()
        self.state.side_effect = [pending, pending, ("committed", object())]
        stages.main("Repair", self.pin)
        self.assertEqual(self.commands()[-1], (*stages.ENTRY, "--live", "--approve-live", "--recover"))
        self.worker.return_value.join.assert_called_once_with()

    def test_successful_process_without_commit_is_incomplete(self):
        with self.assertRaisesRegex(SystemExit, "commitment unverified"):
            stages.main("Install", self.pin)
