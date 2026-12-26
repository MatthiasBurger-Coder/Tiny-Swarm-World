import io
import os
import pty
import select
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from contextlib import ExitStack, nullcontext
from unittest.mock import Mock, patch

from tiny_swarm_world import installer
from tiny_swarm_world.infrastructure.adapters.guided_setup_protocol import GuidedAuthenticationExit
from tiny_swarm_world.infrastructure.adapters.installation.guided_observation import installer_exit
from tiny_swarm_world.infrastructure.process.streaming import BoundedProcessResult
from tiny_swarm_world.infrastructure.adapters.installation import host, configuration, credentials, process, evidence, phase_process, presentation


class TestInstaller(unittest.TestCase):
    def _isolated_install(self, root, *, environment=None, phase=None, runtime="native_linux"):
        source = root / "modules/tsw_core/infra"
        shutil.copytree(Path("modules/tsw_core/infra/config"), source / "config")
        env_file = root / "operator.env"
        env_file.write_text("TSW_SETUP_MAX_CONCURRENCY=2\n", encoding="utf-8")
        env_file.chmod(0o600)
        environment = {
            "TSW_INFRA_ROOT": str(source), "TSW_INSTALL_ENV_FILE": str(env_file),
            "TSW_LIVE_EVIDENCE_ROOT": str(root / "evidence"), **(environment or {}),
        }
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(host, "detect_host_runtime", return_value=installer.HostRuntime(runtime, "test")))
        stack.enter_context(patch.object(host, "authorize_project_filesystem"))
        stack.enter_context(patch.object(process, "ensure_python_environment", return_value="python3"))
        stack.enter_context(patch.object(configuration, "_validate_native_installation_read_only"))
        stack.enter_context(patch.object(evidence, "_probe_git_ignore", return_value=installer._GitProbeResult(False, False, "outside_worktree")))
        stack.enter_context(patch.object(evidence, "_collect_evidence_probe_snapshot", return_value=installer._EvidenceProbeSnapshot("unknown", "unknown", "Linux", "test", "test")))
        run_phase = stack.enter_context(patch.object(process, "_run_phase", side_effect=phase, return_value=0))
        return environment, source, env_file, run_phase

    def test_native_reconcile_runs_setup_without_reset(self):
        with tempfile.TemporaryDirectory() as directory:
            environment, _, _, phase = self._isolated_install(Path(directory))
            prepared = Mock(failures=(), missing_packages=())
            with patch(
                "tiny_swarm_world.infrastructure.composition_native_preparation.build_native_preparation_service",
                return_value=Mock(plan=Mock(return_value=prepared)),
            ):
                result = installer.run(
                    installer.InstallerOptions(
                        service_profile="service-access",
                        confirm_reset=False,
                        non_interactive_live_approval=True,
                        headless=True,
                        allow_wsl_windows_filesystem=False,
                        native_reconcile=True,
                    ),
                    env=environment,
                    cwd=Path.cwd(),
                    reporter=Mock(),
                )
            self.assertEqual(result, 0)
            self.assertEqual(phase.call_count, 1)
            self.assertEqual(phase.call_args.args[0], "live setup")
            evidence_root = Path(environment["TSW_LIVE_EVIDENCE_ROOT"]) / "native_linux"
            evidence_dir = next(evidence_root.iterdir())
            context = (evidence_dir / "context.txt").read_text()
            self.assertIn("fresh_install_reset=skipped", context)
            self.assertIn("reset_skipped_for_native_reconcile=yes", context)
            self.assertFalse((evidence_dir / "reset-run.exit").exists())

    def test_native_preflight_and_dry_run_do_not_bootstrap_or_write_evidence(self):
        for read_only_flag in ("preflight_only", "dry_run"):
            with self.subTest(flag=read_only_flag), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                environment, _, _, phase = self._isolated_install(root)
                prepared = Mock(failures=(), missing_packages=())
                options = installer.InstallerOptions(
                    service_profile="default",
                    confirm_reset=False,
                    non_interactive_live_approval=False,
                    headless=True,
                    allow_wsl_windows_filesystem=False,
                    native_reconcile=True,
                    **{read_only_flag: True},
                )
                with (
                    patch(
                        "tiny_swarm_world.infrastructure.composition_native_preparation.build_native_preparation_service",
                        return_value=Mock(plan=Mock(return_value=prepared)),
                    ),
                    patch.object(process, "ensure_python_environment") as bootstrap,
                ):
                    self.assertEqual(installer.run(options, env=environment, cwd=Path.cwd()), 0)
                bootstrap.assert_not_called()
                phase.assert_not_called()
                self.assertFalse((root / "evidence").exists())

    def test_native_read_only_validation_rejects_invalid_configuration_before_setup_probe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "modules/tsw_core/infra"
            shutil.copytree(Path("modules/tsw_core/infra/config"), source / "config")
            operator_file = root / "operator.env"
            operator_file.write_text("TSW_SETUP_MAX_CONCURRENCY=2\n", encoding="utf-8")
            operator_file.chmod(0o600)
            environment = {
                "TSW_INFRA_ROOT": str(source), "TSW_INSTALL_ENV_FILE": str(operator_file),
                "TSW_LIVE_EVIDENCE_ROOT": str(root / "evidence"),
            }
            (source / "config/compose/swagger/docker-compose.yml").write_text(
                "services: [invalid", encoding="utf-8"
            )
            with patch.object(process, "_run_installer_subprocess") as setup_probe:
                with self.assertRaisesRegex(installer.InstallerError, "configuration or credential preflight"):
                    configuration._validate_native_installation_read_only(
                        installer.InstallerOptions(
                            service_profile="service-access", confirm_reset=False,
                            non_interactive_live_approval=False, headless=True,
                            allow_wsl_windows_filesystem=False, native_reconcile=True,
                            preflight_only=True,
                        ),
                        environment, Path.cwd(), installer.HostRuntime("native_linux", "test"),
                    )
            setup_probe.assert_not_called()
            self.assertFalse((root / "evidence").exists())

    def test_malformed_later_setup_configuration_prevents_installer_reset(self):
        for failure in ("compose", "concurrency", "mirror", "permissions", "proxy", "bridge", "infisical-mode", "infisical-url", "nexus-port"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                environment, source, env_file, phase = self._isolated_install(root, runtime="wsl2", environment={"TSW_WINDOWS_EXPOSURE": "disabled"})
                if failure == "compose":
                    (source / "config/compose/swagger/docker-compose.yml").write_text("services: [private-marker", encoding="utf-8")
                elif failure == "concurrency":
                    environment["TSW_SETUP_MAX_CONCURRENCY"] = "0"
                elif failure == "mirror":
                    environment["TSW_LXC_DOCKER_REGISTRY_MIRROR"] = "http://localhost:5000"
                elif failure == "permissions":
                    env_file.chmod(0o644)
                else:
                    key, value = {
                        "proxy": ("TSW_LXC_PROXY_LISTEN_ADDRESS", "bad"),
                        "bridge": ("TSW_WINDOWS_BRIDGE_TIMEOUT_SECONDS", "0"),
                        "infisical-mode": ("TSW_INFISICAL_PROVIDER_MODE", "external"),
                        "infisical-url": ("TSW_INFISICAL_URL", "https://unselected.example"),
                        "nexus-port": ("TSW_NEXUS_DOCKER_HUB_PROXY_PORT", "   "),
                    }[failure]
                    environment[key] = value
                with self.assertRaises(installer.InstallerError) as raised:
                    installer.run(presentation.parse_args(("--confirm-reset", "--non-interactive-live-approval", "--headless")), env=environment, cwd=Path.cwd(), reporter=Mock())
                phase.assert_not_called()
                self.assertNotIn("private-marker", str(raised.exception))

    def test_reset_and_setup_consume_same_private_configuration_after_original_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            captured = []

            def run_phase(name, command, log, options, environment, cwd, reporter, **kwargs):
                snapshot_root = Path(environment["TSW_INFRA_ROOT"])
                compose = snapshot_root / "config/compose/swagger/docker-compose.yml"
                captured.append((name, snapshot_root, compose.read_bytes(), dict(environment)))
                self.assertTrue((snapshot_root / "config/compose/jenkins/image/Dockerfile").is_file())
                self.assertEqual(0o700, snapshot_root.stat().st_mode & 0o777)
                self.assertEqual(0o600, Path(environment["TSW_INSTALL_ENV_FILE"]).stat().st_mode & 0o777)
                (root / "modules/tsw_core/infra/config/compose/swagger/docker-compose.yml").write_text("invalid: [", encoding="utf-8")
                (root / "operator.env").write_text("TSW_SETUP_MAX_CONCURRENCY=0\n", encoding="utf-8")
                return 0

            environment, _, _, phase = self._isolated_install(root, phase=run_phase, runtime="wsl2", environment={"TSW_WINDOWS_EXPOSURE": "disabled"})
            result = installer.run(presentation.parse_args(("--confirm-reset", "--non-interactive-live-approval", "--headless")), env=environment, cwd=Path.cwd(), reporter=Mock())
            self.assertEqual(0, result)
            self.assertEqual(2, phase.call_count)
            self.assertEqual(captured[0][1:], captured[1][1:])
            self.assertEqual("2", captured[1][3]["TSW_SETUP_MAX_CONCURRENCY"])
            self.assertFalse(captured[0][1].exists())

    def test_snapshot_uses_standard_temporary_root_with_private_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            environment, _, _, _ = self._isolated_install(root)
            selected_temporary_root = root / "temporary"
            selected_temporary_root.mkdir(mode=0o700)
            with patch.object(tempfile, "tempdir", str(selected_temporary_root)):
                with configuration._configuration_snapshot(
                    presentation.parse_args(()), environment, Path.cwd(),
                    installer.HostRuntime("native_linux", "test"),
                ) as prepared:
                    snapshot = Path(prepared["TSW_INFRA_ROOT"])
                    self.assertEqual(selected_temporary_root, snapshot.parent)
                    self.assertEqual(0o700, snapshot.stat().st_mode & 0o777)
            self.assertFalse(snapshot.exists())

    def test_snapshot_rejects_non_native_temporary_storage_before_copying(self):
        for operator_file_present in (True, False):
            with self.subTest(operator_file_present=operator_file_present), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                environment, _, operator_file, phase = self._isolated_install(root)
                if not operator_file_present:
                    operator_file.unlink()
                with (
                    patch.object(configuration, "ProjectFilesystemInspector") as inspector,
                    patch.object(configuration, "_copy_configuration_tree") as copy,
                ):
                    inspector.return_value.inspect.return_value.kind = installer.ProjectFilesystemKind.WINDOWS_MOUNTED
                    with self.assertRaises(installer.InstallerError):
                        with configuration._configuration_snapshot(
                            presentation.parse_args(()), environment, Path.cwd(),
                            installer.HostRuntime("wsl2", "test"),
                        ):
                            self.fail("Unsafe temporary storage must not reach the lifecycle")
                    copy.assert_not_called()
                    phase.assert_not_called()

    def test_snapshot_cleanup_preserves_lifecycle_exception_classification(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            environment, _, _, _ = self._isolated_install(root)
            retained = None
            with self.assertRaisesRegex(OSError, "lifecycle failure"):
                with configuration._configuration_snapshot(presentation.parse_args(()), environment, Path.cwd(), installer.HostRuntime("native_linux", "test")) as prepared:
                    retained = Path(prepared["TSW_INFRA_ROOT"])
                    raise OSError("lifecycle failure")
            self.assertIsNotNone(retained)
            self.assertFalse(retained.exists())

    def test_selected_bridge_registry_override_is_snapshotted_and_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            environment, _, _, _ = self._isolated_install(root)
            registry = root / "bridge-ports.yaml"
            shutil.copyfile(Path("modules/tsw_core/infra/config/ports.yaml"), registry)
            environment["TSW_WINDOWS_BRIDGE_PORT_REGISTRY_PATH"] = str(registry)
            options = presentation.parse_args(())
            with configuration._configuration_snapshot(options, environment, Path.cwd(), installer.HostRuntime("wsl2", "test")) as prepared:
                staged = Path(prepared["TSW_WINDOWS_BRIDGE_PORT_REGISTRY_PATH"])
                original = staged.read_bytes()
                registry.write_text("invalid: [", encoding="utf-8")
                self.assertEqual(original, staged.read_bytes())
                self.assertNotEqual(registry, staged)
            self.assertFalse(staged.exists())
            with self.assertRaises(installer.InstallerError):
                with configuration._configuration_snapshot(options, environment, Path.cwd(), installer.HostRuntime("wsl2", "test")):
                    self.fail("Invalid selected override must not reach the lifecycle")

    def test_snapshot_rejects_symlink_and_special_file_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source"
            source.mkdir()
            (source / "link").symlink_to(Path("modules/tsw_core/infra/config/ports.yaml").resolve())
            with self.assertRaises(OSError):
                configuration._copy_configuration_tree(source, root / "copy")
            (source / "link").unlink()
            os.mkfifo(source / "pipe")
            with self.assertRaises(ValueError):
                configuration._copy_configuration_tree(source, root / "copy2")

    def test_installation_evidence_directory_uses_configured_xdg_state(self):
        with tempfile.TemporaryDirectory() as tempdir:
            state_root = Path(tempdir) / "state"

            evidence_dir = evidence._installation_evidence_directory(
                {"XDG_STATE_HOME": state_root.as_posix()},
                cwd=Path(tempdir) / "checkout",
                host_runtime=installer.HostRuntime("wsl2", "test"),
                run_id="20260903T000000Z",
            )

            self.assertEqual(
                evidence_dir,
                state_root
                / "tiny-swarm-world"
                / "evidence"
                / "installation-tests"
                / "wsl2"
                / "20260903T000000Z",
            )
            self.assertEqual(evidence_dir.stat().st_mode & 0o777, 0o700)

    def test_installation_evidence_directory_uses_explicit_root(self):
        with tempfile.TemporaryDirectory() as tempdir:
            configured_root = Path(tempdir) / "configured"

            evidence_dir = evidence._installation_evidence_directory(
                {"TSW_LIVE_EVIDENCE_ROOT": configured_root.as_posix()},
                cwd=Path(tempdir) / "checkout",
                host_runtime=installer.HostRuntime("native_linux", "test"),
                run_id="20260903T000002Z",
            )

            self.assertEqual(evidence_dir.parent, configured_root / "native_linux")

    def test_installation_evidence_directory_resolves_relative_root_from_checkout(self):
        with tempfile.TemporaryDirectory() as tempdir:
            checkout = Path(tempdir) / "checkout"
            evidence_dir = evidence._installation_evidence_directory(
                {"TSW_LIVE_EVIDENCE_ROOT": "relative-evidence"},
                cwd=checkout,
                host_runtime=installer.HostRuntime("native_linux", "test"),
                run_id="20260903T000003Z",
            )

            self.assertEqual(evidence_dir.parent, checkout / "relative-evidence" / "native_linux")

    def test_installation_evidence_directory_uses_home_when_xdg_state_is_empty(self):
        with tempfile.TemporaryDirectory() as tempdir, patch.object(
            Path,
            "home",
            return_value=Path(tempdir),
        ):
            evidence_dir = evidence._installation_evidence_directory(
                {"XDG_STATE_HOME": ""},
                cwd=Path(tempdir) / "checkout",
                host_runtime=installer.HostRuntime("native_linux", "test"),
                run_id="20260903T000001Z",
            )

            self.assertEqual(
                evidence_dir,
                Path(tempdir)
                / ".local"
                / "state"
                / "tiny-swarm-world"
                / "evidence"
                / "installation-tests"
                / "native_linux"
                / "20260903T000001Z",
            )
            self.assertEqual(evidence_dir.stat().st_mode & 0o777, 0o700)

    def test_fresh_install_requires_operator_provisioned_traefik_htpasswd(self):
        with tempfile.TemporaryDirectory() as tempdir:
            secret_env_file = Path(tempdir) / "live-installation.env"
            with self.assertRaisesRegex(
                installer.InstallerError,
                "TSW_TRAEFIK_GUI_USERS_HTPASSWD",
            ):
                credentials._require_operator_provisioned_traefik_gui_users({}, secret_env_file)

            credentials._require_operator_provisioned_traefik_gui_users(
                {"TSW_TRAEFIK_GUI_USERS_HTPASSWD": "admin:$2y$12$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"},
                secret_env_file,
            )

    def test_ensure_default_config_exports_adds_traefik_dashboard_secret_name(self):
        with tempfile.TemporaryDirectory():
            env: dict[str, str] = {}

            exports = credentials._ensure_default_config_exports(env)

        self.assertEqual(
            exports["TSW_TRAEFIK_GUI_USERS_SECRET_NAME"],
            "tsw_traefik_gui_users",
        )
        self.assertEqual(
            env["TSW_TRAEFIK_GUI_USERS_SECRET_NAME"],
            "tsw_traefik_gui_users",
        )

    def test_ensure_default_config_exports_keeps_existing_secret_names(self):
        with tempfile.TemporaryDirectory():
            env = {
                "TSW_TRAEFIK_TLS_CERT_SECRET_NAME": "custom-cert",
                "TSW_TRAEFIK_TLS_KEY_SECRET_NAME": "custom-key",
                "TSW_TRAEFIK_GUI_USERS_SECRET_NAME": "custom-users",
                "TSW_LIVE_TLS_CA_BUNDLE": "/custom/ca-bundle.pem",
            }

            exports = credentials._ensure_default_config_exports(env)

        self.assertEqual(exports, {})

    def test_ensure_default_config_exports_replaces_empty_secret_names(self):
        env = {
            "TSW_TRAEFIK_TLS_CERT_SECRET_NAME": "",
            "TSW_TRAEFIK_TLS_KEY_SECRET_NAME": "",
            "TSW_TRAEFIK_GUI_USERS_SECRET_NAME": "",
            "TSW_LIVE_TLS_CA_BUNDLE": "/custom/ca-bundle.pem",
        }

        exports = credentials._ensure_default_config_exports(env)

        self.assertEqual(exports["TSW_TRAEFIK_TLS_CERT_SECRET_NAME"], "tsw_traefik_tls_cert")
        self.assertEqual(exports["TSW_TRAEFIK_TLS_KEY_SECRET_NAME"], "tsw_traefik_tls_key")
        self.assertEqual(exports["TSW_TRAEFIK_GUI_USERS_SECRET_NAME"], "tsw_traefik_gui_users")
        self.assertEqual(env["TSW_LIVE_TLS_CA_BUNDLE"], "/custom/ca-bundle.pem")

    def test_default_trust_bundle_uses_external_ca_when_configured(self):
        with tempfile.TemporaryDirectory():
            env = {"TSW_TRAEFIK_CA_CERT_PATH": "/operator/ca.crt"}

            exports = credentials._ensure_default_config_exports(env)

        self.assertEqual(exports["TSW_LIVE_TLS_CA_BUNDLE"], "/operator/ca.crt")

    def test_parse_args_defaults_to_service_access_and_internal_test_credentials(self):
        options = presentation.parse_args(())

        self.assertEqual(options.service_profile, "service-access")
        self.assertFalse(options.confirm_reset)
        self.assertFalse(options.non_interactive_live_approval)
        self.assertFalse(options.headless)
        self.assertFalse(options.allow_wsl_windows_filesystem)

    def test_parse_args_supports_headless_and_noninteractive_approval(self):
        options = presentation.parse_args(
            (
                "--service-profile",
                "default",
                "--confirm-reset",
                "--non-interactive-live-approval",
                "--allow-wsl-windows-filesystem",
                "--headless",
            )
        )

        self.assertEqual(options.service_profile, "default")
        self.assertTrue(options.confirm_reset)
        self.assertTrue(options.non_interactive_live_approval)
        self.assertTrue(options.allow_wsl_windows_filesystem)
        self.assertTrue(options.headless)

    def test_parse_args_rejects_removed_credential_options(self):
        for argv in (("--secrets-mode", "generated"), ("--no-generate-secrets",)):
            with self.subTest(argv=argv), patch.dict("os.environ", {"TSW_SECRETS_MODE": "generated"}):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    presentation.parse_args(argv)

    def test_removed_credential_environment_selector_is_ignored(self):
        with patch.dict("os.environ", {"TSW_SECRETS_MODE": "generated"}):
            options = presentation.parse_args(())

        self.assertFalse(hasattr(options, "secrets_mode"))
        self.assertFalse(hasattr(options, "generate_secrets"))

    def test_internal_test_installer_resolution_preserves_source_identity(self):
        entries = (
            installer.InstallerSecretEntry(
                key="TSW_PORTAINER_ADMIN_PASSWORD",
                source="internal_test_catalog",
                required=True,
            ),
        )
        resolved = credentials._resolve_internal_test_installer_values(
            {
                "TSW_PORTAINER_ADMIN_PASSWORD": "operator-value",
                installer.CREDENTIAL_SOURCE_MAP_ENVIRONMENT: '{"TSW_PORTAINER_ADMIN_PASSWORD":"operator"}',
            },
            entries,
        )

        self.assertEqual("operator-value", resolved.values["TSW_PORTAINER_ADMIN_PASSWORD"])
        self.assertEqual("operator", resolved.sources["TSW_PORTAINER_ADMIN_PASSWORD"].value)

    def test_installer_source_context_is_redacted_to_source_labels(self):
        metadata = evidence._safe_credential_source_metadata(
            {
                installer.CREDENTIAL_SOURCE_MAP_ENVIRONMENT: '{"TSW_PORTAINER_ADMIN_PASSWORD":"default"}',
            }
        )

        self.assertEqual('{"TSW_PORTAINER_ADMIN_PASSWORD":"default"}', metadata)
        self.assertEqual(
            "invalid",
            evidence._safe_credential_source_metadata(
                {installer.CREDENTIAL_SOURCE_MAP_ENVIRONMENT: "not-json"}
            ),
        )

    def test_internal_test_run_routes_resolution_and_maps_resolution_errors(self):
        entries = (
            installer.InstallerSecretEntry(
                key="TSW_PORTAINER_ADMIN_PASSWORD",
                source="internal_test_catalog",
                required=True,
            ),
        )

        class StopAfterResolution(RuntimeError):
            pass

        for resolution_error in (False, True):
            with self.subTest(resolution_error=resolution_error), tempfile.TemporaryDirectory() as tempdir:
                patches = [
                    patch.object(host, "_require_repository"),
                    patch.object(configuration, "_configuration_snapshot", return_value=nullcontext({"TSW_INFRA_ROOT": tempdir})),
                    patch("tiny_swarm_world.infrastructure.adapters.repositories.installer_configuration_repository.InstallerConfigurationRepository.validate_environment"),
                    patch.object(host, "detect_host_runtime",
                        return_value=installer.HostRuntime("wsl2", "test"),
                    ),
                    patch.object(host, "authorize_project_filesystem"),
                    patch.object(process, "ensure_python_environment", return_value="python3"),
                    patch.object(credentials, "_required_installer_secret_entries",
                        return_value=entries,
                    ),
                    patch.object(credentials, "_normalize_infisical_login_email", return_value={}),
                    patch.object(credentials, "_ensure_default_config_exports", return_value={}),
                    patch.object(credentials, "_require_operator_provisioned_traefik_gui_users"),
                    patch.object(evidence, "_probe_git_ignore",
                        return_value=installer._GitProbeResult(False, False, "outside_worktree"),
                    ),
                    patch.object(evidence, "_collect_evidence_probe_snapshot",
                        return_value=installer._EvidenceProbeSnapshot(
                            "unknown", "unknown", "Linux", "test", "test"
                        ),
                    ),
                ]
                if resolution_error:
                    patches.append(
                        patch.object(credentials, "_resolve_internal_test_installer_values",
                            side_effect=credentials.CredentialResolutionError("invalid source metadata"),
                        )
                    )
                else:
                    patches.append(
                        patch.object(evidence, "_write_context",
                            side_effect=StopAfterResolution,
                        )
                    )
                for active_patch in patches:
                    active_patch.start()
                try:
                    options = presentation.parse_args(("--confirm-reset", "--headless"))
                    if resolution_error:
                        with self.assertRaisesRegex(installer.InstallerError, "invalid source metadata"):
                            installer.run(
                                options,
                                env={},
                                cwd=Path(tempdir),
                                reporter=Mock(),
                            )
                    else:
                        with self.assertRaises(StopAfterResolution):
                            installer.run(
                                options,
                                env={},
                                cwd=Path(tempdir),
                                reporter=Mock(),
                            )
                finally:
                    for active_patch in reversed(patches):
                        active_patch.stop()

    def test_detect_host_runtime_maps_typed_wsl2(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            _write_host_signal(
                root,
                "proc/sys/kernel/osrelease",
                "6.1.0-microsoft-standard-WSL2\n",
            )

            runtime = host.detect_host_runtime(
                {"WSL_DISTRO_NAME": "Ubuntu"},
                os_root=root,
                platform_system=lambda: "Linux",
            )

        self.assertEqual(runtime.name, "wsl2")
        self.assertEqual(runtime.detection_source, "wsl2")

    def test_detect_host_runtime_maps_typed_native_linux(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            _write_host_signal(root, "proc/sys/kernel/osrelease", "6.8.0-generic\n")

            runtime = host.detect_host_runtime(
                {},
                os_root=root,
                platform_system=lambda: "Linux",
            )

        self.assertEqual(runtime.name, "native_linux")
        self.assertEqual(runtime.detection_source, "native_linux")

    def test_detect_host_runtime_rejects_wsl1_and_ambiguous_signals(self):
        cases = (
            ("4.4.0-19041-Microsoft", {"WSL_DISTRO_NAME": "Ubuntu"}),
            ("6.8.0-generic", {"WSL_DISTRO_NAME": "Ubuntu"}),
            ("6.1.0-microsoft-standard-WSL2", {}),
        )
        for kernel_release, environment in cases:
            with self.subTest(kernel_release=kernel_release, environment=environment):
                with tempfile.TemporaryDirectory() as temporary_directory:
                    root = Path(temporary_directory)
                    _write_host_signal(
                        root,
                        "proc/sys/kernel/osrelease",
                        kernel_release,
                    )

                    with self.assertRaises(installer.InstallerError):
                        host.detect_host_runtime(
                            environment,
                            os_root=root,
                            platform_system=lambda: "Linux",
                        )

    def test_host_runtime_test_override_requires_explicit_test_mode(self):
        with self.assertRaises(installer.InstallerError):
            host.detect_host_runtime(
                {"TSW_INSTALL_TEST_HOST_RUNTIME": "wsl2"},
                os_root=Path("missing-test-root"),
                platform_system=lambda: "Linux",
            )

        runtime = host.detect_host_runtime(
            {
                "TSW_INSTALL_TEST_MODE": "1",
                "TSW_INSTALL_TEST_HOST_RUNTIME": "wsl2",
            },
            os_root=Path("missing-test-root"),
            platform_system=lambda: "Linux",
        )

        self.assertEqual(runtime.name, "wsl2")
        self.assertEqual(runtime.detection_source, "test_override")

    def test_installer_stops_unsupported_host_before_bootstrap_or_file_writes(self):
        with (
            patch.object(host, "detect_host_runtime",
                side_effect=installer.InstallerError("unsupported host"),
            ),
            patch.object(process, "ensure_python_environment") as ensure_python,
        ):
            with self.assertRaises(installer.InstallerError):
                installer.run(
                    presentation.parse_args(("--confirm-reset",)),
                    env={},
                    cwd=Path.cwd(),
                )

        ensure_python.assert_not_called()

    def test_installer_stops_blocked_wsl_filesystem_before_bootstrap_or_file_writes(self):
        runtime = installer.HostRuntime("wsl2", "test")
        with (
            patch.object(host, "detect_host_runtime", return_value=runtime),
            patch.object(host, "authorize_project_filesystem",
                side_effect=installer.InstallerError(
                    "Windows-mounted WSL project filesystem is blocked."
                ),
            ) as authorize,
            patch.object(process, "ensure_python_environment") as ensure_python,
            patch.object(process.subprocess, "run") as run_process,
        ):
            with self.assertRaises(installer.InstallerError):
                installer.run(
                    presentation.parse_args(("--confirm-reset",)),
                    env={},
                    cwd=Path.cwd(),
                )

        authorize.assert_called_once_with(
            runtime,
            Path.cwd(),
            allow_wsl_windows_filesystem=False,
            env={},
        )
        ensure_python.assert_not_called()
        run_process.assert_not_called()

    def test_installer_orders_host_filesystem_before_dependency_bootstrap(self):
        calls: list[str] = []
        runtime = installer.HostRuntime("wsl2", "test")

        def detect(_: object) -> installer.HostRuntime:
            calls.append("host")
            return runtime

        def authorize(*args: object, **kwargs: object) -> object:
            calls.append("filesystem")
            raise installer.InstallerError("stop after filesystem checkpoint")

        with (
            patch.object(host, "detect_host_runtime", side_effect=detect),
            patch.object(host, "authorize_project_filesystem", side_effect=authorize),
            patch.object(process, "ensure_python_environment",
                side_effect=lambda *args, **kwargs: calls.append("bootstrap"),
            ),
        ):
            with self.assertRaises(installer.InstallerError):
                installer.run(
                    presentation.parse_args(("--confirm-reset",)),
                    env={},
                    cwd=Path.cwd(),
                )

        self.assertEqual(calls, ["host", "filesystem"])

    def test_ensure_python_environment_keeps_wsl_python_when_imports_available(self):
        with tempfile.TemporaryDirectory() as tempdir:
            paths = installer.InstallerPaths(
                secret_env_file=Path(tempdir) / "local.env",
                native_linux_venv=Path(tempdir) / "install-venv",
            )

            with patch.object(process, "_python_imports_available", return_value=True):
                python_bin = process.ensure_python_environment(
                    installer.HostRuntime("wsl2", "test"),
                    paths,
                    {},
                )

        self.assertEqual(python_bin, "python3")

    def test_required_venv_cannot_be_bypassed_by_system_imports_or_skip(self):
        with tempfile.TemporaryDirectory() as directory:
            paths = installer.InstallerPaths(Path(directory) / "local.env", Path(directory) / "venv")
            runtime = installer.HostRuntime("wsl2", "test")
            env = {"TSW_INSTALL_SKIP_NATIVE_DEPENDENCY_BOOTSTRAP": "1"}
            with patch.object(process, "_python_imports_available", return_value=True) as imports:
                with self.assertRaises(installer.InstallerError):
                    process.ensure_python_environment(runtime, paths, env, require_venv=True)
                imports.assert_not_called()
                python = paths.native_linux_venv / "bin/python"
                python.parent.mkdir(parents=True)
                python.touch()
                for settings in (env, {}):
                    self.assertEqual(process.ensure_python_environment(
                        runtime, paths, settings, require_venv=True), str(python))

    def test_ensure_python_environment_bootstraps_wsl_when_imports_are_missing(self):
        with tempfile.TemporaryDirectory() as tempdir:
            paths = installer.InstallerPaths(
                secret_env_file=Path(tempdir) / "local.env",
                native_linux_venv=Path(tempdir) / "install-venv",
            )
            venv_python = paths.native_linux_venv / "bin" / "python"
            commands: list[list[str]] = []

            def fake_imports_available(python_bin: str, env: object) -> bool:
                return python_bin == venv_python.as_posix()

            def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
                commands.append(command)
                if command[:3] == ["python3", "-m", "venv"]:
                    venv_python.parent.mkdir(parents=True)
                    venv_python.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
                    return subprocess.CompletedProcess(command, 0)
                if command[:3] == [venv_python.as_posix(), "-m", "pip"]:
                    return subprocess.CompletedProcess(command, 0)
                return subprocess.CompletedProcess(command, 99)

            with (
                patch.object(process, "_python_imports_available", side_effect=fake_imports_available),
                patch.object(process.subprocess, "run", side_effect=fake_run),
            ):
                python_bin = process.ensure_python_environment(
                    installer.HostRuntime("wsl2", "test"),
                    paths,
                    {},
                )

        self.assertEqual(venv_python.as_posix(), python_bin)
        self.assertEqual(
            commands,
            [
                ["python3", "-m", "venv", paths.native_linux_venv.as_posix()],
                [
                    venv_python.as_posix(),
                    "-m",
                    "pip",
                    "install",
                    "--disable-pip-version-check",
                    "--no-input",
                    "--no-color",
                    "-vv",
                    "--require-hashes",
                    "-r",
                    "requirements.lock",
                    "-r",
                    "requirements.build.lock",
                ],
                [
                    venv_python.as_posix(),
                    "-m",
                    "pip",
                    "install",
                    "--no-index",
                    "--disable-pip-version-check",
                    "--no-deps",
                    "--no-build-isolation",
                    "-e",
                    ".",
                ],
            ],
        )

    def test_installer_subprocess_timeout_is_configurable_and_positive(self):
        self.assertEqual(
            12.5,
            process._installer_subprocess_timeout_seconds(
                {installer.INSTALLER_SUBPROCESS_TIMEOUT_ENVIRONMENT: "12.5"}
            ),
        )
        with self.assertRaises(installer.InstallerError):
            process._installer_subprocess_timeout_seconds(
                {installer.INSTALLER_SUBPROCESS_TIMEOUT_ENVIRONMENT: "0"}
            )

    def test_installer_subprocess_timeout_is_reported_as_installer_error(self):
        with patch.object(
            process.subprocess,
            "run",
            side_effect=subprocess.TimeoutExpired(["python3", "-m", "pip"], 1),
        ):
            with self.assertRaisesRegex(installer.InstallerError, "timed out"):
                process._run_installer_subprocess(
                    ["python3", "-m", "pip"],
                    env={},
                    check=False,
                    timeout_seconds=1,
                )

    def test_normalized_email_value_removes_accidental_literal_quote(self):
        self.assertEqual(
            credentials._normalized_email_value("'admin@tiny-swarm-world.local"),
            "admin@tiny-swarm-world.local",
        )

    def test_git_ignore_probe_batches_worktree_and_ignore_decision(self):
        completed = subprocess.CompletedProcess(
            ["git", "check-ignore"],
            returncode=0,
        )
        with patch.object(process.subprocess, "run", return_value=completed) as run:
            result = evidence._probe_git_ignore(Path("/tmp/repository"), ".tiny-swarm-world/")

        run.assert_called_once()
        self.assertEqual(
            result,
            installer._GitProbeResult(True, True, "ignored"),
        )

    def test_git_ignore_probe_classifies_optional_failures(self):
        for returncode, expected in (
            (1, (True, False, "not_ignored")),
            (128, (False, False, "outside_worktree")),
        ):
            with self.subTest(returncode=returncode):
                completed = subprocess.CompletedProcess(
                    ["git", "check-ignore"],
                    returncode=returncode,
                )
                with patch.object(process.subprocess, "run", return_value=completed):
                    result = evidence._probe_git_ignore(
                        Path("/tmp/repository"),
                        ".tiny-swarm-world/",
                    )

                self.assertEqual(
                    (result.inside_worktree, result.path_ignored, result.status),
                    expected,
                )

    def test_phase_group_switching_uses_explicit_environment_only(self):
        env = {"TSW_INSTALL_COMMAND_GROUP": "lxd"}
        with tempfile.TemporaryDirectory() as temporary_dir:
            root = Path(temporary_dir)
            with patch.object(phase_process, "_run_bounded_process", return_value=(0, False, False)) as bounded_process:
                result = process._run_phase(
                    "setup", "echo ready", root / "phase.log",
                    installer.InstallerOptions(
                        service_profile="default", confirm_reset=False,
                        non_interactive_live_approval=False, headless=True,
                        allow_wsl_windows_filesystem=False,
                    ), env, root, Mock(),
                )

        self.assertEqual(result, 0)
        self.assertEqual(bounded_process.call_args.args[0], ["bash", "-lc", "sg lxd -c 'echo ready'"])
        self.assertEqual(env, {"TSW_INSTALL_COMMAND_GROUP": "lxd"})

    def test_evidence_probe_snapshot_coalesces_git_and_system_metadata(self):
        calls = []

        def optional_text(command, *, cwd=None):
            calls.append((command, cwd))
            if command[0] == "git":
                return "HEAD -> main, origin/main\x001234567"
            return "Linux 6.18.33-test x86_64"

        git_probe = installer._GitProbeResult(True, True, "ignored")
        with patch.object(process, "_run_optional_text", side_effect=optional_text):
            with patch.object(evidence, "_read_text", return_value="6.18.33-test\n"):
                snapshot = evidence._collect_evidence_probe_snapshot(
                    Path("/tmp/repository"),
                    git_probe,
                )

        self.assertEqual(snapshot.git_branch, "main")
        self.assertEqual(snapshot.git_head, "1234567")
        self.assertEqual(snapshot.platform_system, "Linux")
        self.assertEqual(snapshot.kernel_release, "6.18.33-test")
        self.assertEqual(snapshot.proc_osrelease, "6.18.33-test")
        self.assertEqual([command for command, _ in calls], [
            ("git", "show", "-s", "--format=%D%x00%h", "HEAD"),
            ("uname", "-srm"),
        ])

    def test_evidence_probe_snapshot_uses_unknown_for_optional_failures(self):
        git_probe = installer._GitProbeResult(True, True, "ignored")
        with patch.object(process, "_run_optional_text", return_value="unknown"):
            with patch.object(evidence, "_read_text", return_value=""):
                snapshot = evidence._collect_evidence_probe_snapshot(
                    Path("/tmp/repository"),
                    git_probe,
                )

        self.assertEqual(
            snapshot,
            installer._EvidenceProbeSnapshot("unknown", "unknown", "unknown", "unknown", "unknown"),
        )

    def test_required_installer_secret_entries_come_from_manifest(self):
        entries = credentials._required_installer_secret_entries(
            Path("modules/tsw_core/infra/config/secrets/infisical-secrets.yaml")
        )
        keys = {entry.key for entry in entries}

        self.assertIn("TSW_PORTAINER_ADMIN_PASSWORD", keys)
        self.assertIn("TSW_INFISICAL_REDIS_PASSWORD", keys)
        self.assertNotIn("TSW_TRAEFIK_TLS_CERT_SECRET_NAME", keys)

    def test_installer_manifest_rejects_non_boolean_required(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.yaml"
            manifest.write_text("secrets:\n- key: TSW_TEST_PASSWORD\n  type: managed_secret\n  source: internal_test_catalog\n  required: 'false'\n", encoding="utf-8")
            with self.assertRaisesRegex(installer.InstallerError, "boolean"):
                credentials._required_installer_secret_entries(manifest)

    def test_installer_manifest_parser_error_does_not_echo_content(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.yaml"
            manifest.write_text("secrets: [sensitive-marker", encoding="utf-8")
            with self.assertRaises(installer.InstallerError) as caught:
                credentials._required_installer_secret_entries(manifest)
            self.assertNotIn("sensitive-marker", str(caught.exception))

    def test_required_installer_secret_entries_reject_type_source_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "infisical-secrets.yaml"
            manifest.write_text(
                "secrets:\n"
                "  - key: TSW_MISMATCHED_PASSWORD\n"
                "    type: external_user_secret\n"
                "    source: internal_test_catalog\n"
                "    required: true\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(installer.InstallerError, "type/source mismatch"):
                credentials._required_installer_secret_entries(manifest)

    def test_confirm_reset_reports_missing_noninteractive_input(self):
        options = installer.InstallerOptions(
            service_profile="service-access",
            confirm_reset=False,
            non_interactive_live_approval=False,
            headless=False,
            allow_wsl_windows_filesystem=False,
        )

        with patch("builtins.input", side_effect=EOFError):
            with self.assertRaisesRegex(installer.InstallerError, "was not provided"):
                presentation._confirm_reset(options)


    def test_suggested_checks_for_phase_returns_phase_specific_commands(self):
        self.assertEqual(
            presentation._suggested_checks_for_phase("setup platform"),
            (
                "incus exec swarm-manager -- docker node ls",
                "incus exec swarm-manager -- docker service ls",
            ),
        )
        self.assertEqual(
            presentation._suggested_checks_for_phase(
                "setup platform",
                log_text="first_failure_reason: apt_repository_unreachable",
            ),
            (
                "./tsw doctor network",
                "./tsw network repair --linux-forwarding --apply",
            ),
        )
        self.assertEqual(
            presentation._suggested_checks_for_phase("reset platform"),
            ("incus list", "docker context ls"),
        )
        self.assertEqual(presentation._suggested_checks_for_phase("preflight"), ())

    def test_fallback_install_event_renderer_covers_status_branches(self):
        install_started = installer._FallbackInstallEvent(
            event_type="INSTALL_STARTED",
            status="STARTED",
            step="Install",
            message="starting",
        )
        step_started = installer._FallbackInstallEvent(
            event_type="STEP_STARTED",
            status="STARTED",
            step="Preflight",
            target="host",
            message="checking",
            sequence=1,
            total=2,
        )
        succeeded = installer._FallbackInstallEvent(
            event_type="STEP_SUCCEEDED",
            status="SUCCEEDED",
            step="Preflight",
            message="done",
        )
        unknown = installer._FallbackInstallEvent(
            event_type="STEP_SKIPPED",
            status="SKIPPED",
            step="Preflight",
            target="host",
        )

        self.assertEqual(
            presentation._render_fallback_install_event(install_started),
            ("Tiny Swarm World Installer", "  RUNNING starting"),
        )
        self.assertEqual(
            presentation._render_fallback_install_event(step_started),
            ("[1/2] Preflight", "  RUNNING checking"),
        )
        self.assertEqual(presentation._render_fallback_install_event(succeeded), ("  OK      done",))
        self.assertEqual(presentation._render_fallback_install_event(unknown), ("  SKIPPED host",))

    def test_default_install_completion_summary_is_line_based(self):
        output = io.StringIO()

        with redirect_stdout(output):
            presentation._print_install_completion_summary(
                0,
                Path(".tiny-swarm-world/evidence/install"),
                stream=output,
            )

        rendered = output.getvalue()
        self.assertEqual(
            rendered.splitlines(),
            [
                "Installation completed successfully.",
                "Evidence directory: .tiny-swarm-world/evidence/install",
            ],
        )
        self.assertNotIn("{", rendered)
        self.assertNotIn("[", rendered)

    def test_confirm_reset_default_output_is_a_readable_line(self):
        options = installer.InstallerOptions(
            service_profile="service-access",
            confirm_reset=True,
            non_interactive_live_approval=False,
            headless=True,
            allow_wsl_windows_filesystem=False,
        )
        output = io.StringIO()

        with redirect_stdout(output):
            presentation._confirm_reset(options)

        rendered = output.getvalue()
        self.assertEqual(
            rendered.strip(),
            "Fresh-install reset confirmed by explicit --confirm-reset flag.",
        )
        self.assertNotIn("{", rendered)
        self.assertNotIn("[", rendered)

    def test_log_tail_suppresses_structured_blocks_but_keeps_evidence_reference(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            log_path = Path(temporary_directory) / "setup-run.log"
            log_path.write_text(
                "\n".join(
                    (
                        "human-readable failure detail",
                        "{",
                        '  \"secret\": \"retain only in evidence\",',
                        '  \"status\": \"failed\"',
                        "}",
                    )
                ),
                encoding="utf-8",
            )
            output = io.StringIO()

            with redirect_stderr(output):
                presentation._print_tail(log_path, "Last log lines")

        rendered = output.getvalue()
        self.assertIn("human-readable failure detail", rendered)
        self.assertIn("structured log block omitted from console", rendered)
        self.assertIn(log_path.as_posix(), rendered)
        self.assertNotIn('"secret":', rendered)

    def test_run_phase_preserves_child_exits_timeout_and_interruption(self):
        options = installer.InstallerOptions(
            service_profile="service-access", confirm_reset=True,
            non_interactive_live_approval=True, headless=True,
            allow_wsl_windows_filesystem=True,
        )
        for process_result, expected_code, expected_status in (
            ((0, False, False), 0, "SUCCEEDED"),
            ((1, False, False), 1, "FAILED"),
            ((2, False, False), 2, "FAILED"),
            ((37, False, False), 37, "FAILED"),
            ((-15, True, False), 124, "TIMED_OUT"),
            ((-2, False, True), 130, "INTERRUPTED"),
        ):
            with (
                self.subTest(process_result=process_result),
                tempfile.TemporaryDirectory() as directory,
                patch.object(phase_process, "_run_bounded_process", return_value=process_result) as run_process,
                redirect_stdout(io.StringIO()),
            ):
                reporter = Mock()
                root = Path(directory)
                code = process._run_phase("setup", "unused", root / "phase.log", options, {}, root, reporter)
                event = reporter.report.call_args.args[0]
                self.assertEqual(expected_code, code)
                self.assertEqual(expected_status, event.status.value)
                run_process.assert_called_once()

    def test_recorded_sudo_refresh_does_not_override_workflow_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sudo = root / "sudo"
            records = root / "records"
            sudo.write_text(
                '#!/bin/sh\nprintf "%s\\n" "$*" >> "$SUDO_RECORDS"\n'
                'test "$*" = "-n -v"\n'
            )
            sudo.chmod(0o700)
            command = phase_process._RECORDED_SUDO_REFRESH.replace("/usr/bin/sudo", str(sudo)).replace(
                "/usr/bin/sleep 30", "/usr/bin/sleep 0.02"
            ) + 'until [ -f "$SUDO_RECORDS" ] && /usr/bin/grep -qx -- "-n -v" "$SUDO_RECORDS"; do /usr/bin/sleep 0.02; done; exit 37'
            completed = subprocess.run(
                ["/bin/sh", "-c", command], env={**os.environ, "SUDO_RECORDS": str(records)}, timeout=5,
            )
            self.assertEqual(completed.returncode, 37)
            self.assertTrue(records.read_text().splitlines())
            self.assertEqual(set(records.read_text().splitlines()), {"-n -v"})

    def test_guided_recording_keeps_sudo_input_out_of_output_log(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / "phase.log"
            sudo = root / "fake-sudo"
            sudo.write_text(
                '#!/bin/sh\ntest "$*" = "-v" || exit 3\n'
                'printf "Fixture sudo prompt: "\nIFS= read -r password\n'
                'test "$password" = "fixture-secret"\n'
            )
            sudo.chmod(0o700)
            auth = phase_process._RECORDED_AUTH.replace("/usr/bin/sudo", shlex.quote(str(sudo)))
            refresh = phase_process._RECORDED_SUDO_REFRESH.replace("/usr/bin/sudo", shlex.quote(str(sudo)))
            master, slave = pty.openpty()
            try:
                def run_recorder(command, **kwargs):
                    with subprocess.Popen(
                        command, stdin=slave, stdout=subprocess.PIPE, start_new_session=True,
                        cwd=kwargs["cwd"], env=kwargs["env"],
                    ) as child:
                        try:
                            assert child.stdout is not None
                            output = b""
                            deadline = time.monotonic() + 5
                            while b"Fixture sudo prompt:" not in output:
                                remaining = deadline - time.monotonic()
                                if remaining <= 0 or not select.select([child.stdout], [], [], remaining)[0]:
                                    self.fail("Recorder did not display the authentication prompt")
                                chunk = os.read(child.stdout.fileno(), 4096)
                                self.assertTrue(chunk, "Recorder exited before authentication")
                                output += chunk
                            os.write(master, b"fixture-secret\n")
                            child.communicate(timeout=5)
                            return BoundedProcessResult(child.returncode)
                        finally:
                            if child.poll() is None:
                                child.kill()

                with (
                    patch.object(phase_process, "_RECORDED_AUTH", auth),
                    patch.object(phase_process, "_RECORDED_SUDO_REFRESH", refresh),
                    patch.object(phase_process, "_run_bounded_process", side_effect=run_recorder) as bounded,
                    redirect_stdout(io.StringIO()) as notice,
                ):
                    result = phase_process._run_guided_recording(
                        'case "$(/usr/bin/stty -a)" in *" -echo "*) exit 4;; esac\n'
                        'printf "setup dispatched\\n"', log, root, {**os.environ, "SHELL": "/invalid"}, 10,
                    )
            finally:
                os.close(master)
                os.close(slave)
            self.assertEqual(result, BoundedProcessResult(0))
            self.assertIn("Wait for its sudo prompt", notice.getvalue())
            self.assertIn("setup dispatched", log.read_text())
            self.assertNotIn("fixture-secret", log.read_text())
            launch = bounded.call_args.args[0]
            self.assertEqual(launch[:9],
                             ["/usr/bin/env", "SHELL=/bin/sh", "script", "-q", "-e",
                              "--echo", "never", "--log-out", str(log)])
            self.assertIsNone(bounded.call_args.kwargs["stdin"])

    def test_recorder_claim_distinguishes_authentication_from_dispatched_setup(self):
        for result, outcome in (
            (BoundedProcessResult(66), GuidedAuthenticationExit.FAILED),
            (BoundedProcessResult(67), GuidedAuthenticationExit.TIMED_OUT),
            (BoundedProcessResult(-15, timed_out=True), GuidedAuthenticationExit.TIMED_OUT),
            (BoundedProcessResult(-2, interrupted=True), GuidedAuthenticationExit.INTERRUPTED),
            (BoundedProcessResult(1), GuidedAuthenticationExit.RECORDER_FAILED),
        ):
            with self.subTest(result=result), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                log = root / "setup.log"
                gate = log.with_suffix(".launch-claim")
                with patch.object(phase_process, "_run_bounded_process", return_value=result), redirect_stdout(io.StringIO()):
                    self.assertIs(phase_process._run_guided_recording("unused", log, root, {}, 10), outcome)
                    self.assertEqual(installer_exit(outcome, guided=True), int(outcome))
                    with self.assertRaises(FileExistsError):
                        gate.mkdir()
                gate.rmdir()

                def dispatch(*args, **kwargs):
                    gate.mkdir()
                    return result

                with patch.object(phase_process, "_run_bounded_process", side_effect=dispatch), redirect_stdout(io.StringIO()):
                    self.assertIs(phase_process._run_guided_recording("unused", log, root, {}, 10), result)
        for outcome in GuidedAuthenticationExit:
            self.assertEqual(installer_exit(int(outcome), guided=True), 1)
            self.assertEqual(installer_exit(int(outcome), guided=False), int(outcome))

    def test_run_phase_emits_distinct_timeout_and_terminates_process(self):
        class Reporter:
            def __init__(self) -> None:
                self.events: list[object] = []

            def report(self, event: object) -> None:
                self.events.append(event)

        reporter = Reporter()
        options = installer.InstallerOptions(
            service_profile="service-access",
            confirm_reset=True,
            non_interactive_live_approval=True,
            headless=True,
            allow_wsl_windows_filesystem=True,
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            log_file = Path(temporary_directory) / "phase.log"
            exit_code = process._run_phase(
                "bounded phase",
                "sleep 1",
                log_file,
                options,
                {"TSW_INSTALL_PHASE_TIMEOUT_SECONDS": "0.05"},
                Path(temporary_directory),
                reporter,
            )

        self.assertEqual(124, exit_code)
        self.assertEqual("TIMED_OUT", getattr(reporter.events[-1], "status").value)

    @unittest.skipUnless(shutil.which("script"), "terminal recorder is required")
    def test_run_phase_preserves_interactive_consent_input(self):
        repository = Path(__file__).resolve().parents[3]
        consent_command = shlex.join([
            sys.executable,
            "-c",
            "import sys\n"
            "try:\n"
            "    answer = input('Continue? [y/N]: ')\n"
            "except EOFError:\n"
            "    answer = ''\n"
            "sys.exit(0 if answer.strip().lower() == 'y' else 2)\n",
        ])
        for headless, answer, expected in (
            (False, "y\n", 0),
            (False, "n\n", 2),
            (True, "y\n", 2),
        ):
            with self.subTest(headless=headless, answer=answer):
                with tempfile.TemporaryDirectory() as temporary_directory:
                    log_file = Path(temporary_directory) / "consent.log"
                    harness = (
                        "import os; from pathlib import Path; "
                        "from tiny_swarm_world import installer; from tiny_swarm_world.infrastructure.adapters.installation import process; "
                        "options = installer.InstallerOptions("
                        "service_profile='service-access', confirm_reset=True, "
                        "non_interactive_live_approval=False, "
                        f"headless={headless}, allow_wsl_windows_filesystem=False); "
                        "raise SystemExit(process._run_phase("
                        f"'consent probe', {consent_command!r}, Path({str(log_file)!r}), "
                        "options, dict(os.environ, TSW_INSTALL_PHASE_TIMEOUT_SECONDS='5'), "
                        "Path.cwd()))"
                    )
                    result = subprocess.run(
                        [sys.executable, "-c", harness],
                        cwd=repository,
                        env=dict(os.environ, PYTHONPATH=str(repository / "modules/tsw_core/src")),
                        input=answer,
                        capture_output=True,
                        text=True,
                        timeout=15,
                        check=False,
                    )
                    self.assertEqual(expected, result.returncode, result.stdout + result.stderr)
                    self.assertIn("Continue? [y/N]:", log_file.read_text())

    def test_reset_failure_guidance_explains_privileged_lxc_block(self):
        log_text = "\n".join(
            (
                "classification: managed_nodes_reset_blocked",
                "first_failure_mismatch_reasons: unsafe_instance_config",
                "first_failure_unsafe_instance_settings: security.privileged",
            )
        )

        lines = presentation._reset_failure_guidance_lines(log_text)

        rendered = "\n".join(lines)
        self.assertIn("security.privileged", rendered)
        self.assertIn("incus profile get docker-swarm security.privileged", rendered)
        self.assertIn("disposable Tiny Swarm World nodes", rendered)

    def test_reset_failure_guidance_stays_silent_for_other_reset_blocks(self):
        lines = presentation._reset_failure_guidance_lines(
            "\n".join(
                (
                    "classification: managed_nodes_reset_blocked",
                    "first_failure_mismatch_reasons: unsafe_instance_devices",
                )
            )
        )

        self.assertEqual(lines, ())

    def test_setup_failure_guidance_explains_apt_repository_reachability(self):
        lines = presentation._setup_failure_guidance_lines(
            "first_failure_reason: apt_repository_unreachable"
        )

        rendered = "\n".join(lines)
        self.assertIn("APT repositories", rendered)
        self.assertIn("./tsw doctor network", rendered)
        self.assertIn("./tsw network repair --linux-forwarding --apply", rendered)
        self.assertIn("does not change iptables", rendered)

    def test_setup_network_guidance_covers_precise_install_failure_reasons(self):
        for reason in (
            "docker_apt_gpg_unreachable", "docker_apt_repository_unreachable",
            "apt_dns_resolution_failed", "apt_no_route_to_host",
        ):
            with self.subTest(reason=reason):
                log = f"first_failure_reason: {reason}"
                self.assertIn("./tsw doctor network", "\n".join(
                    presentation._setup_failure_guidance_lines(log)
                ))
                self.assertIn("./tsw doctor network", presentation._suggested_checks_for_phase(
                    "live setup", log_text=log
                ))

    def test_setup_failure_guidance_stays_silent_for_other_setup_blocks(self):
        self.assertEqual(presentation._setup_failure_guidance_lines("failed_to_apply"), ())


def _write_host_signal(root: Path, relative_path: str, text: str) -> None:
    path = root / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_ports_registry(root: Path, ports: tuple[int, ...]) -> None:
    registry = root / "modules/tsw_core/infra" / "config" / "ports.yaml"
    registry.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "ranges: []",
        "ports:",
    ]
    for index, port in enumerate(ports):
        lines.extend(
            (
                f"  - id: port-{index}",
                f"    service_id: service-{index}",
                f"    internal_port: {port}",
                f"    external_port: {port}",
                "    exposure: diagnostic",
                "    protocol: tcp",
            )
        )
    registry.write_text("\n".join(lines) + "\n", encoding="utf-8")


class TestInstallerPortConfigurationBoundary(unittest.TestCase):
    def test_bridge_ports_are_loaded_from_structured_yaml(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "modules/tsw_core/infra/config/ports.yaml"
            path.parent.mkdir(parents=True)
            path.write_text(
                "ranges: []\nports: [{external_port: 10080, protocol: tcp, id: web, service_id: web, internal_port: 80, exposure: diagnostic}, "
                "{id: udp, service_id: udp, internal_port: 53, external_port: 10053, protocol: udp, exposure: diagnostic}]",
                encoding="utf-8",
            )
            self.assertEqual(host._windows_wsl_bridge_expected_ports(root), (10080,))

    def test_bridge_ports_reject_malformed_registry_instead_of_partial_result(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "modules/tsw_core/infra/config/ports.yaml"
            path.parent.mkdir(parents=True)
            path.write_text("ranges: []\nports: [{external_port: 10080}]", encoding="utf-8")
            with self.assertRaisesRegex(installer.InstallerError, "Port registry configuration is invalid"):
                host._windows_wsl_bridge_expected_ports(root)


if __name__ == "__main__":
    unittest.main()
