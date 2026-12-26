import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from modules.tsw_windows_wsl import experimental as exp
from modules.tsw_windows_wsl import session_inventory
from modules.tsw_windows_wsl.access import binding
from tiny_swarm_world.infrastructure import composition_platform


class SessionInventoryTests(unittest.TestCase):
    def test_logon_token_and_live_transport_are_both_required(self):
        with patch.object(exp, "inspect_bridge", side_effect=[True, False]) as inspect:
            for logon in ("", "1", "1-0", "0-2", "1-245\n"):
                self.assertFalse(session_inventory.verify(logon))
            inspect.assert_not_called()
            self.assertTrue(session_inventory.verify("1-245"))
            self.assertFalse(session_inventory.verify("1-245"))
            self.assertEqual(inspect.call_count, 2)

    def test_stdio_requires_manifest_from_this_checkout_and_every_port(self):
        with TemporaryDirectory() as tmp, patch.object(exp, "default_project_paths") as paths, \
                patch.object(exp, "stdio_ready", side_effect=[True, False]) as live:
            root = paths.return_value.repository_root = Path(tmp)
            binding.prepare(root, "A", True)
            manifest = root / ".tiny-swarm-world/wsl-host-binding/host-bindings.json"
            with patch.dict(os.environ, {"WSL_DISTRO_NAME": "A", "TSW_HOST_BINDINGS_PATH": str(root)}, clear=True):
                self.assertFalse(exp.inspect_bridge())
                live.assert_not_called()
                os.environ["TSW_HOST_BINDINGS_PATH"] = str(manifest)
                self.assertTrue(exp.inspect_bridge())
                live.assert_called_once_with(root, exp.PORTS)
                self.assertFalse(exp.inspect_bridge())
                self.assertEqual(live.call_count, 2)
                manifest.write_text('{"transport":"service"}')
                with self.assertRaisesRegex(ValueError, "target changed"):
                    exp.inspect_bridge()
                self.assertEqual(live.call_count, 2)


INFISICAL = {
    "TSW_INFISICAL_" + key: "fixture"
    for key in ("LOGIN_EMAIL", "BOOTSTRAP_ADMIN_PASSWORD", "ENCRYPTION_KEY",
                "AUTH_SECRET", "POSTGRES_PASSWORD", "REDIS_PASSWORD")
}


class ExperimentalTests(unittest.TestCase):
    def test_binding_repeat_and_changed_guest(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaisesRegex(ValueError, "Explicit guest"):
                binding.prepare(root, "auto", True)
            binding.prepare(root, "A", False)
            self.assertFalse(list(root.iterdir()))
            binding.prepare(root, "A", True)
            target = root / ".tiny-swarm-world/wsl-host-binding"
            manifest = target / "host-bindings.json"
            self.assertEqual(json.loads(manifest.read_text()), dict(version=1, transport="stdio", distro="A"))
            self.assertIn("verified", binding.prepare(root, "A", True))
            with self.assertRaises(ValueError):
                binding.prepare(root, "B", True)
            manifest.chmod(0o666)
            with self.assertRaisesRegex(ValueError, "ownership"):
                binding.prepare(root, "A", True)
            manifest.chmod(0o600)
            extra = manifest.with_name("extra.ps1")
            extra.write_text("foreign")
            with self.assertRaisesRegex(ValueError, "Unexpected"):
                binding.prepare(root, "A", True)
            self.assertEqual(extra.read_text(), "foreign")

    def test_failed_staging_and_foreign_target(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            parent = root / ".tiny-swarm-world"
            with patch.object(binding, "verify", side_effect=ValueError("drift")), self.assertRaises(ValueError):
                binding.prepare(root, "A", True)
            self.assertEqual(list(parent.iterdir()), [])
            target = parent / "wsl-host-binding"
            target.symlink_to(root)
            with self.assertRaises(ValueError):
                binding.prepare(root, "A", True)
            self.assertTrue(target.is_symlink())

    def test_setup_and_recovery_export_only_missing_traefik_names(self):
        from tiny_swarm_world.domain.configuration.configuration_contract import TRAEFIK_SECRET_NAME_DEFAULTS

        cert = "TSW_TRAEFIK_TLS_CERT_SECRET_NAME"
        initial = {**INFISICAL, cert: "operator_cert", "TSW_TRAEFIK_TLS_KEY_SECRET_NAME": ""}
        expected = {**INFISICAL, **TRAEFIK_SECRET_NAME_DEFAULTS, cert: initial[cert]}

        def verify_exports(command):
            from tiny_swarm_world.domain.configuration.configuration_contract import validate_traefik_htpasswd

            actual = dict(os.environ)
            validate_traefik_htpasswd(actual.pop("TSW_TRAEFIK_GUI_USERS_HTPASSWD"))
            self.assertTrue(all(actual[k] == v for k, v in expected.items()))
            raise SystemExit(1)

        with (TemporaryDirectory() as folder, patch.dict(os.environ, initial, clear=True),
              patch.object(exp, "cli", side_effect=verify_exports)):
            initial["TSW_INSTALL_ENV_FILE"] = os.environ["TSW_INSTALL_ENV_FILE"] = str(Path(folder) / "none")
            for recovery in ([], ["--recover"]):
                with self.assertRaises(SystemExit):
                    exp.main(["--live", "--approve-live", *recovery])
                self.assertEqual(dict(os.environ), initial)

    def test_dashboard_bootstrap_precedence_and_rejection(self):
        from tiny_swarm_world.domain.configuration.internal_test_credentials import internal_test_credential

        key = "TSW_TRAEFIK_GUI_USERS_HTPASSWD"
        with TemporaryDirectory() as folder:
            path = Path(folder) / "operator.env"
            for value, expected in ((None, "file:{SHA}fixture"), (" ", internal_test_credential(key)),
                                    ("process:{SHA}fixture", "process:{SHA}fixture"), ("invalid", None)):
                path.write_text(f"{key}='file:{{SHA}}fixture'\n")
                path.chmod(0o600)
                initial = {**INFISICAL, "TSW_INSTALL_ENV_FILE": str(path)}
                if value is not None:
                    initial[key] = value
                for recovery in ([], ["--recover"]):
                    with (self.subTest(recovery=recovery, supplied=value is not None),
                          patch.dict(os.environ, initial, clear=True), patch.object(exp, "cli") as cli):
                        if expected is None:
                            with self.assertRaises(SystemExit):
                                exp.main(["--live", "--approve-live", *recovery])
                            cli.assert_not_called()
                        else:
                            cli.side_effect = lambda _: self.assertTrue(os.environ[key] == expected)
                            exp.main(["--live", "--approve-live", *recovery])
                            cli.assert_called_once()
                        self.assertTrue(dict(os.environ) == initial)

    def test_protected_credentials_reach_live_and_recovery_only_during_dispatch(self):
        from tiny_swarm_world.infrastructure import composition_runtime as runtime

        def verify(command):
            self.assertEqual(os.environ["TSW_INFISICAL_LOGIN_EMAIL"], "fixture")
            self.assertEqual(os.environ["TSW_INFISICAL_AUTH_SECRET"], "process")
            self.assertEqual(os.environ["TSW_INFISICAL_POSTGRES_PASSWORD"], "override")
            self.assertNotIn("TSW_INFRA_ROOT", os.environ)
            steps = runtime._infisical_bootstrap_steps(runtime.ServiceStackProfile.SERVICE_ACCESS, cli=Mock())
            self.assertEqual(len(steps), 1)
            raise SystemExit(1)

        with TemporaryDirectory() as folder:
            path = Path(folder) / "operator.env"
            override = Path(folder) / "override.env"
            path.write_text("TSW_INFRA_ROOT=ignored\n" + "".join(f"{k}={v}\n" for k, v in INFISICAL.items()))
            override.write_text("TSW_INFISICAL_POSTGRES_PASSWORD=override\nTSW_INFISICAL_AUTH_SECRET=ignored\n")
            for source in (path, override):
                source.chmod(0o600)
            initial = {"TSW_INSTALL_ENV_FILE": str(path), "TSW_BOOTSTRAP_SECRET_ENV_FILE": str(override),
                       "TSW_INFISICAL_AUTH_SECRET": "process"}
            with (patch.dict(os.environ, initial, clear=True), patch.object(exp, "cli", side_effect=verify) as cli,
                  patch.object(runtime, "InfisicalBootstrapHttpClient")):
                for recovery in ([], ["--recover"]):
                    with self.assertRaises(SystemExit) as stopped:
                        exp.main(["--live", "--approve-live", *recovery])
                    self.assertEqual(stopped.exception.code, 1)
                    self.assertEqual(dict(os.environ), initial)
                self.assertEqual(cli.call_count, 2)

    def test_provisioned_inputs_match_linux_and_exclude_host_controls(self):
        from modules.tsw_windows_wsl.setup_credentials import installer_exports
        from tiny_swarm_world.infrastructure.composition_installation import prepare_bootstrap_environment

        with TemporaryDirectory() as folder:
            path = Path(folder) / "operator.env"
            path.write_text("TSW_DEPLOYMENT_VERIFY_TIMEOUT_SECONDS=120\nTSW_INFRA_ROOT=ignored\nPATH=ignored\n")
            path.chmod(0o600)
            initial = {"TSW_INSTALL_ENV_FILE": str(path)}
            with patch.dict(os.environ, initial, clear=True):
                expected = prepare_bootstrap_environment(initial, Path.cwd())
                exports = installer_exports()
                self.assertEqual(dict(os.environ), initial)
                self.assertNotIn("PATH", exports)
                self.assertNotIn("TSW_INFRA_ROOT", exports)
                for key in (*INFISICAL, "TSW_CREDENTIAL_SOURCE_MAP", "TSW_DEPLOYMENT_VERIFY_TIMEOUT_SECONDS",
                            "TSW_TRAEFIK_GUI_USERS_HTPASSWD"):
                    self.assertTrue(exports[key] == expected[key], key)

    def test_unsafe_or_invalid_inputs_stop_before_setup(self):
        with TemporaryDirectory() as folder, patch.object(exp, "cli") as cli:
            path = Path(folder) / "operator.env"
            with patch.dict(os.environ, {"TSW_INSTALL_ENV_FILE": str(path)}, clear=True):
                for mode in (0o644, 0o600):
                    values = INFISICAL if mode == 0o644 else {**INFISICAL, "TSW_DEPLOYMENT_VERIFY_TIMEOUT_SECONDS": "bad"}
                    path.write_text("".join(f"{k}={v}\n" for k, v in values.items()))
                    path.chmod(mode)
                    for recovery in ([], ["--recover"]):
                        with self.assertRaises(SystemExit) as stopped:
                            exp.main(["--live", "--approve-live", *recovery])
                        self.assertNotIn("fixture", str(stopped.exception))
                        self.assertIsNone(exp.setup_host_factory.get())
                cli.assert_not_called()

    @patch.dict(os.environ, INFISICAL, clear=True)
    def test_explicit_consent_and_scoped_dispatch(self):
        baseline = exp.setup_host_factory.get()
        self.assertIsNone(baseline)
        with TemporaryDirectory() as folder, patch.object(exp, "cli") as cli:
            os.environ["TSW_INSTALL_ENV_FILE"] = str(Path(folder) / "none")
            for args in ([], ["--live"], ["--approve-live"], ["--live", "--approve-live", "cleanup"]):
                with self.assertRaises(SystemExit):
                    exp.main(args)
            cli.assert_not_called()
            for recovery in ([], ["--recover"]):
                def check(command):
                    self.assertIs(exp.setup_host_factory.get(), exp.experimental_host)
                    self.assertEqual(command, ["setup", "run", "--live", "--approve-live",
                                               *recovery, "--service-profile", "service-access"])
                    raise SystemExit(1)

                cli.side_effect = check
                with self.assertRaises(SystemExit):
                    exp.main(["--live", "--approve-live", *recovery])
                self.assertIs(exp.setup_host_factory.get(), baseline)

    def test_default_and_experimental_bindings_are_disjoint(self):
        consent = exp.LiveConsent(True, confirmed=True)
        default = composition_platform.build_host_preparation_service(consent)
        self.assertEqual(set(default.adapters), {exp.HostEnvironmentKind.NATIVE_LINUX})
        detector = Mock()
        detector.detect.return_value.remediation = ()
        with patch.object(exp, "build_host_environment_detector", return_value=detector), \
                patch.object(exp, "inspect_bridge", side_effect=[True, False]) as inspect:
            service = exp.experimental_host(consent)
            for kind in (exp.HostEnvironmentKind.NATIVE_LINUX, exp.HostEnvironmentKind.UNKNOWN_UNSUPPORTED):
                detector.detect.return_value.environment = kind
                self.assertFalse(service.prepare().succeeded)
            detector.detect.return_value.environment = exp.HostEnvironmentKind.WSL2
            self.assertFalse(exp.experimental_host(exp.LiveConsent(False)).prepare().succeeded)
            self.assertFalse(service.cleanup().succeeded)
            inspect.assert_not_called()
            self.assertTrue(service.prepare().succeeded)
            self.assertFalse(service.verify().succeeded)
            self.assertEqual(inspect.call_count, 2)

    def test_inventory_failure_cannot_trigger_mutation_or_leak_details(self):
        with patch.object(exp, "inspect_bridge", side_effect=OSError("private detail")), \
                patch.object(binding, "prepare") as apply:
            adapter = exp.ExperimentalHost()
            for result in (adapter.prepare(), adapter.verify(), adapter.cleanup()):
                self.assertEqual(result.status, exp.HostPreparationStatus.BLOCKED)
                self.assertFalse(result.changed)
                self.assertNotIn("private detail", result.message)
            apply.assert_not_called()
