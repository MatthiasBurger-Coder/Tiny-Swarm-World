"""Upgrade transport contracts. No Windows, privileged or live commands."""
from contextlib import redirect_stderr
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from modules.tsw_windows_wsl import update


SOURCE_REVISION = '346f4a43dbdc43380e7bc703ab185bc06746965b'
TARGET_REVISION = 'b3de7fa16e24c5702d61f855851c6c3255871489'


def successor_policy(targets, executable=()):
    return update.policy.Successors(source_revision=SOURCE_REVISION, target_revision=TARGET_REVISION,
                                    targets=targets, executable=executable)


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.args = ["/home/operator/installed", SOURCE_REVISION, TARGET_REVISION, "--inspect-relay"]
        self.command = ["product", "upgrade", "--to", "0.5.0"]
        self.enterContext(patch.dict(os.environ, WSL_DISTRO_NAME="Guest", TSW_INFRA_ROOT="/wrong"))
        self.output = self.enterContext(redirect_stderr(StringIO()))
        self.checkout = self.enterContext(patch.object(update.workspace, "verify_checkout"))
        self.record = self.enterContext(patch.object(update, "JsonManifestRepository"))
        self.record.return_value.load.return_value.manifest = None
        self.relay = self.enterContext(patch.object(update, "verify_relay"))
        self.cli = self.enterContext(patch("tiny_swarm_world.__main__.cli"))

    def test_wsl_json_consent_requires_an_answer_and_keeps_stdout_clean(self):
        from tiny_swarm_world.infrastructure.adapters.cli.consent import _live_consent_from_args
        from tiny_swarm_world.domain.preflight import LIVE_CONSENT_PROMPT

        args = Mock(product_upgrade_command=True, json=True, live=True, approve_live=False)
        with patch.dict(os.environ, TSW_WSL_MANAGEMENT_REVISION="a" * 40):
            for answer, expected in (("", False), ("no\n", False), ("yes\n", True)):
                with patch("sys.stdin", StringIO(answer)), patch("sys.stdout", StringIO()) as output:
                    self.assertEqual(_live_consent_from_args(args).accepted, expected)
                    self.assertEqual(output.getvalue(), "")
        self.assertEqual(self.output.getvalue().count(LIVE_CONSENT_PROMPT), 3)

    def test_preview_anchors_existing_checkout_and_preserves_consent(self):
        update.main(self.args)
        self.checkout.assert_called_once_with(Path(self.args[0]), SOURCE_REVISION, upgrade_source=True)
        self.assertEqual(os.environ["TSW_REPOSITORY_ROOT"], self.args[0])
        self.assertNotIn("TSW_INFRA_ROOT", os.environ)
        self.cli.assert_called_once_with([*self.command, "--preview", "--json"])
        for value in (SOURCE_REVISION, TARGET_REVISION, "Windows", "Linux", "journal"):
            self.assertIn(value, self.output.getvalue())

    def successor_fixture(self):
        os.environ["TSW_WSL_MANAGEMENT_REVISION"] = "e" * 40
        self.management = self.enterContext(patch.object(update.stages, "qualify"))
        self.correlation = sha256(b"creation").hexdigest()
        self.checkpoint = self.enterContext(patch.object(update, "read_checkpoint", return_value=b"creation"))
        self.qualify = self.enterContext(patch.object(update.session_link, "qualify_installation"))
        self.packages = self.enterContext(patch.object(update.workspace, "verify_packages"))
        source = update.WSL_BETA_SOURCE.product
        target = source.model_copy(update={"release": "beta-fixture", "revision": "d" * 40})
        pin = update.WSL_BETA_SOURCE.model_copy(update={"product": target})
        self.enterContext(patch.object(update.policy, "reviewed_successors", return_value=successor_policy((pin,))))
        self.record.return_value.load.return_value.manifest = Mock(
            host="wsl2", schema_version=2, product=source, installation_profile=Mock())
        return [self.args[0], source.revision, target.revision, "--inspect-relay",
                "--session-correlation", self.correlation], pin

    def test_successor_preview_resolves_the_linux_tag_and_preserves_checks(self):
        args, pin = self.successor_fixture()
        with patch.object(update.workspace, "directory") as directory:
            update.main([*args, "--infrastructure", "/home/operator/private"])
            directory.assert_called_once_with(Path("/home/operator/private"), private=True)
        self.management.assert_called_once_with("e" * 40)
        self.packages.assert_called_once_with()
        self.assertEqual(self.qualify.call_args_list, [call(Path(args[0]), "Guest")] * 2)
        self.assertEqual(self.checkpoint.call_args_list, [call(Path(args[0]))] * 2)
        self.assertEqual(os.environ["TSW_INFRA_ROOT"], "/home/operator/private")
        self.cli.assert_called_once_with(["product", "upgrade", "--to", pin.product.release, "--preview", "--json"])
        self.assertEqual(self.relay.call_count, 2)
        for value in (args[1], args[2], pin.product.release, "Activation unavailable"):
            self.assertIn(value, self.output.getvalue())

    def test_successor_rejects_mutation_and_ambiguous_pins_before_inspection(self):
        args, pin = self.successor_fixture()
        for extra in (["--apply"], ["--resume"], ["--inventory", "/home/operator/file"]):
            with self.assertRaises(SystemExit):
                update.main([*args, *extra])
        for revision in (args[2].upper(), args[2][:8], args[2] + "\u200b"):
            with self.assertRaises(SystemExit):
                update.main([*args[:2], revision, *args[3:]])
        for field, value in (("revision", "b" * 40), ("release", "beta-other")):
            other = pin.model_copy(update={"product": pin.product.model_copy(update={field: value})})
            with patch.object(update.policy, "reviewed_successors", return_value=successor_policy((pin, other))), self.assertRaises(SystemExit):
                update.main(args)
        self.checkout.assert_not_called()
        self.relay.assert_not_called()
        self.cli.assert_not_called()

    def executable_fixture(self):
        args, pin = self.successor_fixture()
        self.enterContext(patch.object(update.policy, "reviewed_successors", return_value=successor_policy((pin,), executable=(pin.product.revision,))))
        return args, pin

    def test_executable_successor_previews_before_apply_recovery_and_repeat_without_auto_consent(self):
        args, pin = self.executable_fixture()
        update.main([*args, "--apply"])
        self.record.return_value.load.return_value.manifest.product = pin.product
        update.main([*args, "--apply", "--resume"])
        update.main([*args, "--apply"])
        self.assertIn(f"Current manifest: {pin.product.release}", self.output.getvalue())
        self.assertNotIn("Activation unavailable", self.output.getvalue())
        self.assertEqual(self.cli.call_args_list, [
            call(["product", "upgrade", "--to", pin.product.release, mode, "--json", *extra])
            for extra in ([], ["--recover"], []) for mode in ("--preview", "--live")
        ])
        self.assertEqual(self.checkpoint.call_count, 9)
        self.assertEqual(self.relay.call_count, 9)

    def test_executable_successor_blocks_changed_creation_between_preview_and_live(self):
        args, pin = self.executable_fixture()
        self.checkpoint.side_effect = [b"creation", b"changed"]
        with self.assertRaises(SystemExit) as stopped:
            update.main([*args, "--apply"])
        self.assertEqual(stopped.exception.code, 1)
        self.cli.assert_called_once_with(["product", "upgrade", "--to", pin.product.release, "--preview", "--json"])

    def test_executable_successor_rejects_adoption_recovery_overrides_and_target_drift(self):
        args, pin = self.executable_fixture()
        for extra in (["--inventory", "/home/operator/file"],
                      ["--resume", "--infrastructure", "/home/operator/private"]):
            with self.assertRaises(SystemExit):
                update.main([*args, "--apply", *extra])
        self.record.return_value.load.return_value.manifest.product = pin.product.model_copy(
            update={"dependency_lock": "sha256:" + "0" * 64})
        with self.assertRaises(SystemExit):
            update.main([*args, "--apply", "--resume"])
        self.relay.assert_not_called()
        self.cli.assert_not_called()

    def test_only_successor_requires_a_canonical_session_correlation(self):
        args, _ = self.successor_fixture()
        for invalid in (args[:-2], [*self.args, *args[-2:]], *(
                [*args[:-1], value] for value in ("", "a" * 63, "a" * 65, "A" * 64, "a" * 64 + "\n"))):
            with self.assertRaises(SystemExit):
                update.main(invalid)
        self.qualify.assert_not_called()
        self.checkout.assert_not_called()
        self.checkpoint.assert_not_called()
        self.cli.assert_not_called()

    def test_successor_requires_management_pin_and_package_identity(self):
        args, _ = self.successor_fixture()
        for revision in (None, "bad", "A" * 40):
            if revision is None:
                os.environ.pop("TSW_WSL_MANAGEMENT_REVISION")
            else:
                os.environ["TSW_WSL_MANAGEMENT_REVISION"] = revision
            with self.assertRaises(SystemExit):
                update.main(args)
        self.management.assert_not_called()
        os.environ["TSW_WSL_MANAGEMENT_REVISION"] = "e" * 40
        self.management.side_effect = update.workspace.CheckoutRevisionMismatch(args[1])
        with self.assertRaises(SystemExit) as stopped:
            update.main(args)
        self.assertNotIn("Observed checkout HEAD", str(stopped.exception.code))
        self.management.side_effect = None
        self.packages.side_effect = ValueError("private")
        with self.assertRaises(SystemExit):
            update.main(args)
        self.qualify.assert_not_called()
        self.cli.assert_not_called()

    def test_successor_refuses_missing_or_changed_creation_before_preview(self):
        args, _ = self.successor_fixture()
        for checkpoint in (None, b"changed", OSError("private")):
            self.checkpoint.side_effect = [checkpoint]
            with self.assertRaises(SystemExit):
                update.main(args)
        self.relay.assert_not_called()
        self.cli.assert_not_called()

    def test_successor_rechecks_creation_after_success_failure_and_interrupt(self):
        args, _ = self.successor_fixture()
        for outcome, expected in ((None, 1), (SystemExit(2), 2), (SystemExit(130), 130)):
            self.checkpoint.side_effect = [b"creation", b"changed"]
            self.cli.side_effect = outcome
            with self.assertRaises(SystemExit) as stopped:
                update.main(args)
            self.assertEqual(stopped.exception.code, expected)
        self.assertEqual(self.cli.call_count, 3)
        self.assertEqual(self.checkpoint.call_count, 6)
        self.assertEqual(self.relay.call_count, 6)
        self.assertNotIn(self.correlation, self.output.getvalue())

    def test_successor_rechecks_creation_even_when_relay_observation_fails(self):
        args, _ = self.successor_fixture()
        self.relay.side_effect = [("a", "b", "42"), OSError("sensitive-test-detail")]
        self.checkpoint.side_effect = [b"creation", ValueError("sensitive-test-detail")]
        with self.assertRaises(SystemExit) as stopped:
            update.main(args)
        self.assertEqual(stopped.exception.code, 1)
        self.assertEqual(self.checkpoint.call_count, 2)
        self.assertNotIn("sensitive-test-detail", self.output.getvalue())

    def test_successor_requires_the_original_scoped_manifest(self):
        args, pin = self.successor_fixture()
        snapshot = self.record.return_value.load.return_value
        for manifest in (None, Mock(host="wsl2", schema_version=2, product=pin.product),
                         Mock(host="wsl2", schema_version=2, product=update.WSL_BETA_SOURCE.product,
                              installation_profile=None)):
            snapshot.manifest = manifest
            with self.assertRaises(SystemExit):
                update.main(args)
        self.relay.assert_not_called()
        self.cli.assert_not_called()

    def test_rejects_bad_pair_inventory_and_ownership_before_dispatch(self):
        for args in ([self.args[0], "a" * 40, *self.args[2:]], [*self.args, "--resume", "--inventory", "/bad"]):
            with self.assertRaises(SystemExit):
                update.main(args)
        self.checkout.assert_not_called()
        self.checkout.side_effect = ValueError("private")
        with self.assertRaises(SystemExit):
            update.main(self.args)
        self.relay.assert_not_called()
        self.checkout.side_effect = None
        self.relay.side_effect = ValueError("private")
        with self.assertRaises(SystemExit):
            update.main([*self.args, "--apply"])
        self.assertNotIn("private", self.output.getvalue())
        self.cli.assert_not_called()

    def test_mismatch_reports_only_known_checkout_labels_before_reading_state(self):
        for observed, label in (
            ("1780746861b9e09ed3abf4717ee63229a1819a15", "package 0.6.3"),
            (TARGET_REVISION, "release 0.5.0 (target checkout)"),
            ("a" * 40, "unknown revision"),
            ("private\ninput", "unknown revision"),
        ):
            with self.subTest(label=label):
                self.checkout.side_effect = update.workspace.CheckoutRevisionMismatch(observed)
                with self.assertRaises(SystemExit) as stopped:
                    update.main([*self.args, "--apply"])
                message = str(stopped.exception.code)
                self.assertIn(f"Observed checkout HEAD: {label}", message)
                self.assertIn("Manifest not checked", message)
                self.assertIn(SOURCE_REVISION, message)
                self.assertIn(TARGET_REVISION, message)
                if label == "unknown revision":
                    self.assertNotIn(observed, message)
        self.record.assert_not_called()
        self.relay.assert_not_called()
        self.cli.assert_not_called()

    def test_beta_lineage_labels_never_admit_a_transition(self):
        labels = json.loads(Path(__file__).with_name("revision_labels.json").read_text(encoding="utf-8"))
        self.assertEqual(len(set(labels.values())), 5)
        for revision, label in labels.items():
            with self.subTest(revision=revision):
                self.assertIn(f"Observed checkout HEAD: {label}.", update.revision_refusal(revision))
                for near in (revision[:8], revision + "\u200b", revision.upper()):
                    self.assertIn("Observed checkout HEAD: unknown revision.", update.revision_refusal(near))
                for target in labels:
                    with self.assertRaises(SystemExit):
                        update.main([self.args[0], revision, target, "--inspect-relay", "--apply"])
        self.checkout.assert_not_called()
        self.record.assert_not_called()
        self.relay.assert_not_called()
        self.cli.assert_not_called()

    def test_rejects_unknown_installed_revision(self):
        self.record.return_value.load.return_value.manifest = Mock(
            host="wsl2", product=Mock(release="0.4.0", revision="a" * 40))
        with self.assertRaises(SystemExit):
            update.main([*self.args, "--apply"])
        self.relay.assert_not_called()
        self.cli.assert_not_called()

    def test_binds_private_overrides_for_initial_run_only(self):
        private = "/home/operator/private infra"
        with patch.object(update.workspace, "directory") as directory:
            update.main([*self.args, "--apply", "--infrastructure", private])
            directory.assert_called_once_with(Path(private), private=True)
            self.assertEqual(os.environ["TSW_INFRA_ROOT"], private)
            with self.assertRaises(SystemExit):
                update.main([*self.args, "--resume", "--infrastructure", private])
            update.main([*self.args, "--resume"])
            self.assertNotIn("TSW_INFRA_ROOT", os.environ)

    def test_failed_preview_never_applies(self):
        self.cli.side_effect = SystemExit(1)
        with self.assertRaises(SystemExit):
            update.main([*self.args, "--apply"])
        self.cli.assert_called_once_with([*self.command, "--preview", "--json"])
        self.assertEqual(self.relay.call_count, 2)

    def test_replacement_during_preview_blocks_live_dispatch(self):
        baseline = ("a", "b", "42")
        for replacement in (("c", "b", "42"), ("a", "c", "42"), ("a", "b", "43"), OSError("sensitive-test-detail")):
            with self.subTest(replacement=replacement):
                self.cli.reset_mock()
                self.relay.side_effect = [baseline, replacement]
                with self.assertRaises(SystemExit) as stopped:
                    update.main([*self.args, "--apply"])
                self.assertEqual(stopped.exception.code, 1)
                self.cli.assert_called_once_with([*self.command, "--preview", "--json"])
        self.assertNotIn("sensitive-test-detail", self.output.getvalue())

    def test_unverified_after_live_preserves_original_failure_without_retry(self):
        baseline = ("a", "b", "42")
        for outcome, expected in ((None, 1), (SystemExit(130), 130), (SystemExit(2), 2)):
            with self.subTest(expected=expected):
                self.cli.reset_mock()
                self.cli.side_effect = [None, outcome]
                failure = RuntimeError if expected == 130 else OSError
                self.relay.side_effect = [baseline, baseline, failure("sensitive-test-detail")]
                with self.assertRaises(SystemExit) as stopped:
                    update.main([*self.args, "--apply", "--resume"])
                self.assertEqual(stopped.exception.code, expected)
                self.assertEqual(self.cli.call_count, 2)
        self.assertEqual(self.output.getvalue().count("Linux may have committed"), 3)
        self.assertNotIn("sensitive-test-detail", self.output.getvalue())

    def test_keyboard_interrupt_still_observes_relay(self):
        self.cli.side_effect = [None, KeyboardInterrupt()]
        with self.assertRaises(KeyboardInterrupt):
            update.main([*self.args, "--apply"])
        self.assertEqual(self.relay.call_count, 3)

    def test_interruption_recovery_repeat_recheck_ownership_and_delegate(self):
        self.cli.side_effect = [None, SystemExit(130), None, None, None, None]
        with tempfile.TemporaryDirectory() as directory, patch.object(update.workspace, "directory"):
            inventory = Path(directory) / "inventory.json"
            inventory.write_text("{}")
            inventory.chmod(0o600)
            with self.assertRaises(SystemExit) as stopped:
                update.main([*self.args, "--apply", "--inventory", str(inventory)])
            self.assertEqual(stopped.exception.code, 130)
        update.main([*self.args, "--apply", "--resume"])
        self.record.return_value.load.return_value.manifest = Mock(
            host="wsl2", product=Mock(release="0.5.0", revision=TARGET_REVISION))
        update.main([*self.args, "--apply"])
        self.assertIn("Current manifest: 0.5.0", self.output.getvalue())
        self.assertEqual(self.relay.call_args_list, [call("Guest")] * 9)
        self.assertEqual(self.cli.call_args_list, [
            call([*self.command, mode, "--json", *extra])
            for extra in (["--adoption-manifest", str(inventory)], ["--recover"], [])
            for mode in ("--preview", "--live")
        ])


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(update.install_units, "check_transport"))

    @staticmethod
    def systemctl(action, *args):
        if action == "show":
            return ("a" if args[-1] == update.install_units.START else "b") * 32
        return "active" if action == "is-active" else "enabled"

    def test_missing_or_invalid_unit_identity_blocks_before_privileged_reads(self):
        with (
            patch.object(update.install_units, "check_units"),
            patch.object(update.install_units, "systemctl") as show,
            patch.object(update.subprocess, "check_output") as read,
        ):
            for identity in ("", "0" * 32, "invalid"):
                show.side_effect = ["active", identity]
                with self.assertRaises(ValueError):
                    update.verify_relay("Guest")
            read.assert_not_called()

    def test_refuses_unowned_or_changed_files_before_stdio_inspection(self):
        path = Mock()
        path.resolve.return_value = path
        path.parent.stat.return_value = Mock(st_uid=0, st_mode=0o40755)
        with (
            patch.object(update.install_units, "check_units"),
            patch.object(update.install_units, "unit_files", return_value={path: b"expected"}),
            patch.object(update.install_units, "systemctl", side_effect=self.systemctl),
            patch.object(update.subprocess, "check_output", return_value="changed") as read,
        ):
            path.lstat.return_value = Mock(st_uid=123, st_mode=0o100600)
            with self.assertRaises(ValueError):
                update.verify_relay("Guest")
            read.assert_not_called()
            path.lstat.return_value.st_uid = 0
            with self.assertRaises(ValueError):
                update.verify_relay("Guest")
            read.assert_called_once()
            self.assertEqual(read.call_args.args[0][-2], "/usr/bin/sha256sum")

    def test_management_transport_requires_a_live_identity(self):
        with (
            patch.object(update.install_units, "check_units"),
            patch.object(update.install_units, "unit_files", return_value={}),
            patch.object(update.install_units, "systemctl", side_effect=self.systemctl),
            patch.object(update, "stdio_identity", side_effect=[None, ("registration", 123)]) as identity,
            patch.object(update.subprocess, "check_output") as read,
        ):
            with self.assertRaisesRegex(ValueError, "Stdio"):
                update.verify_relay("Guest")
            self.assertEqual(update.verify_relay("Guest"), ("a" * 32, "registration", 123))
            identity.assert_called_with(Path.cwd(), update.PORTS)
            read.assert_not_called()
