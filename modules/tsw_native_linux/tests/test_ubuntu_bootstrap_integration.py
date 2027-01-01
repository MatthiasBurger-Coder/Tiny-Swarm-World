"""Joined BOOT-W02 owners with mocked process I/O, never real APT or pip."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from modules.tsw_core.tests.support.module_fixture import copy_core_source

from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from modules.tsw_native_linux.tests.test_prepare_linux import QUALIFIED
from tiny_swarm_world.application.services.native_preparation import NativePreparationService
from tiny_swarm_world.application.ports.installation import HostRuntime, InstallerError
from tiny_swarm_world.infrastructure.adapters.installation import process, python_packages
from tiny_swarm_world.infrastructure.adapters.installation.python_packages import (
    INDEX_OVERRIDE,
    PythonPackageError,
)
from tiny_swarm_world.infrastructure.adapters.native_package_manager import AptHostPackageManager
from tiny_swarm_world.prepare_linux import main, _prepare_python_dependencies

ROOT = Path(__file__).resolve().parents[3]


class UbuntuJoinedBootstrapTests(unittest.TestCase):
    def setUp(self):
        boundary = patch("tiny_swarm_world.prepare_linux.run_incus_preparation", return_value=0)
        self.incus_boundary = boundary.start()
        self.addCleanup(boundary.stop)
        network = patch("tiny_swarm_world.prepare_linux.run_network_preparation", return_value=0)
        self.network_boundary = network.start()
        self.addCleanup(network.stop)

    def test_locked_download_failure_resumes_from_preparation_checkpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            copy_core_source(ROOT, root)
            shutil.copytree(ROOT / "modules/tsw_core/infra/config", root / "modules/tsw_core/infra/config")
            for name in ("requirements.lock", "requirements.build.lock", "pyproject.toml"):
                shutil.copyfile(ROOT / name, root / name)
            installed: set[str] = set()
            package_commands = []
            python_commands = []
            pip_environments = []
            runtime_ready = False

            def package_run(command, **kwargs):
                package_commands.append(command)
                if command[0] == "dpkg-query":
                    if command[-1] == "incus-client":
                        return subprocess.CompletedProcess(command, 0, "7.8\n" * 3, "")
                    return subprocess.CompletedProcess(command, 0 if command[-1] in installed else 1,
                                                       "install ok installed" if command[-1] in installed else "", "")
                if command[0] == "apt-cache":
                    return subprocess.CompletedProcess(command, 0, "  Candidate: 1.2.3\n", "")
                if "install" in command:
                    installed.update(item.split("=", 1)[0] for item in command[command.index("--") + 1:])
                return subprocess.CompletedProcess(command, 0, "", "")

            def python_run(command, **kwargs):
                nonlocal runtime_ready
                python_commands.append(command)
                if command[1:3] == ["-m", "venv"]:
                    target = Path(command[3])
                    (target / "bin").mkdir(parents=True, exist_ok=True)
                    (target / "bin/python").touch()
                    (target / "pyvenv.cfg").write_text("home = /usr/bin\n")
                if "--require-hashes" in command:
                    pip_environments.append(kwargs["env"])
                    if len(pip_environments) == 1:
                        return subprocess.CompletedProcess(command, 1, (
                            "Could not fetch URL https://user:fixture-password@mirror.invalid/simple/requests/: "
                            "connection error: [Errno 104] Connection reset by peer - skipping\n"
                            "ERROR: No matching distribution found for requests==2.34.2"
                        ))
                if "--no-build-isolation" in command:
                    runtime_ready = True
                return subprocess.CompletedProcess(command, 0)

            runner = Mock(run_text=Mock(side_effect=package_run))
            manager = AptHostPackageManager(runner, candidate_consent=lambda candidates: True,
                                            target_snapshot=lambda: ("ubuntu", "24.04"))
            service = NativePreparationService(Mock(inspect=Mock(return_value=QUALIFIED)), manager, prerequisites_only=True)
            previous = Path.cwd()
            os.chdir(root)
            try:
                with (
                    patch.dict(os.environ, {
                        "TSW_NATIVE_LINUX_VENV": str(root / "venv"),
                        "XDG_STATE_HOME": str(root / "state"),
                        "PIP_INDEX_URL": "https://mirror.invalid/simple/",
                        "PIP_EXTRA_INDEX_URL": "https://extra.invalid/simple/",
                        "PIP_FIND_LINKS": "/unused",
                        "PIP_TRUSTED_HOST": "mirror.invalid",
                        "PIP_QUIET": "1",
                    }),
                    patch("tiny_swarm_world.prepare_linux.build_native_preparation_service", return_value=service),
                    patch("tiny_swarm_world.infrastructure.adapters.incus_packages.provision",
                          side_effect=lambda verify: (verify(), installed.add("incus"))),
                    patch("tiny_swarm_world.infrastructure.adapters.host.native_preparation._os_release", return_value={"VERSION_ID": "24.04"}),
                    patch("tiny_swarm_world.infrastructure.composition_installation.detect_host_runtime", return_value=HostRuntime("native_linux", "fixture")),
                    patch("tiny_swarm_world.infrastructure.composition_installation._python_imports_available", side_effect=lambda *args: runtime_ready),
                    patch.object(process, "_python_imports_available", side_effect=lambda *args: runtime_ready),
                    patch.object(process, "_run_installer_subprocess", side_effect=python_run),
                    patch.object(python_packages, "run_process", side_effect=python_run),
                    patch("builtins.input", return_value="yes"),
                    redirect_stdout(io.StringIO()),
                    redirect_stderr(io.StringIO()) as errors,
                ):
                    self.assertEqual(main(()), 1)
                    self.assertIn("Python package source transport failed", errors.getvalue())
                    self.assertNotIn("fixture-password", errors.getvalue())
                    self.incus_boundary.assert_not_called()
                    self.network_boundary.assert_not_called()
                    state = root / "state/tiny-swarm-world/bootstrap"
                    checkpoint = state / "python.state.json"
                    saved_python = json.loads(checkpoint.read_text())
                    self.assertEqual(saved_python["record"]["status"], "failed")
                    self.assertNotIn("fixture-password", checkpoint.read_text())
                    saved_packages = (state / "packages.state.json").read_bytes()
                    initial_package_mutations = sum("apt-get" in command for command in package_commands)
                    with patch.dict(os.environ, {INDEX_OVERRIDE: "https://approved.invalid/simple/"}):
                        self.assertEqual(main(()), 0)
                    self.assertEqual((state / "packages.state.json").read_bytes(), saved_packages)
                    self.assertEqual(json.loads(checkpoint.read_text())["record"]["status"], "succeeded")
                    initial_python_commands = len(python_commands)
                    self.assertEqual(main(()), 0)
                    self.assertEqual(sum("apt-get" in command for command in package_commands), initial_package_mutations)
                    self.assertEqual(len(python_commands), initial_python_commands)
            finally:
                os.chdir(previous)
            self.assertEqual(len(python_commands), 5)
            self.assertIn("--require-hashes", python_commands[1])
            self.assertIn("requirements.build.lock", python_commands[1])
            self.assertEqual(python_commands[1], python_commands[3])
            self.assertEqual(pip_environments[0]["PIP_INDEX_URL"], "https://mirror.invalid/simple/")
            self.assertEqual(pip_environments[0]["PIP_QUIET"], "0")
            self.assertEqual(
                {key: value for key, value in pip_environments[1].items() if key.startswith("PIP_")},
                {"PIP_CONFIG_FILE": os.devnull, "PIP_INDEX_URL": "https://approved.invalid/simple/", "PIP_QUIET": "0"},
            )
            self.assertIn("--no-deps", python_commands[4])
            self.assertIn("--no-build-isolation", python_commands[4])
            self.assertTrue((root / "venv/pyvenv.cfg").is_file())
            self.assertTrue(all(item.endswith("=1.2.3") for command in package_commands if "install" in command
                                for item in command[command.index("--") + 1:]))

    def test_locked_pip_failures_have_distinct_redacted_diagnostics(self):
        missing = "ERROR: No matching distribution found for fixture==1.0"
        private_url = "https://fixture-secret@mirror.invalid/simple/fixture/"
        cases = (
            (f"Could not fetch URL {private_url}: 404 Client Error: Not Found - skipping\n{missing}",
             "did not provide a compatible locked distribution"),
            (f"Could not fetch URL {private_url}: 503 Server Error: Unavailable - skipping\n{missing}",
             "source transport failed"),
            (f"ERROR: HTTP error 403 while getting {private_url}", "source transport failed"),
            ("error: incomplete-download\nFailed to download after 6 attempts", "source transport failed"),
            ("pip._vendor.requests.exceptions.ReadTimeout: fixture-secret", "source transport failed"),
            ("ERROR: THESE PACKAGES DO NOT MATCH THE HASHES FROM THE REQUIREMENTS FILE.\n"
             f"    {private_url}", "hash verification failed"),
        )
        for output, diagnostic in cases:
            with self.subTest(diagnostic=diagnostic), patch.object(
                python_packages, "run_process", return_value=subprocess.CompletedProcess([], 1, output)
            ) as run:
                with self.assertRaisesRegex(PythonPackageError, diagnostic) as error:
                    python_packages.install_locked_packages(Path("venv/bin/python"), {}, timeout=10)
                self.assertNotIn("fixture-secret", str(error.exception))
                run.assert_called_once()

    def test_rejects_unsafe_explicit_index_before_running_pip(self):
        for index in ("", "http://mirror.invalid/simple/", "https://user:secret@mirror.invalid/",
                      "https://mirror.invalid/?token=secret", "https://mirror.invalid:bad/"):
            with (
                self.subTest(index=index),
                patch.object(process, "_python_imports_available", return_value=False),
                patch.object(process, "_run_installer_subprocess") as run,
            ):
                paths = process.InstallerPaths(Path("unused"), Path("unused-venv"))
                with self.assertRaisesRegex(PythonPackageError, "requires a trusted HTTPS index"):
                    process.ensure_python_environment(HostRuntime("native_linux", "fixture"), paths,
                                                      {INDEX_OVERRIDE: index})
                run.assert_not_called()

    def test_ac4_probe_timeout_is_actionable_and_does_not_prompt_or_bootstrap(self):
        with (
            patch("tiny_swarm_world.infrastructure.composition_installation._python_imports_available", side_effect=InstallerError("timed out")),
            patch("tiny_swarm_world.infrastructure.composition_installation.ensure_python_environment") as bootstrap,
            patch("builtins.input") as prompt,
            redirect_stderr(io.StringIO()) as output,
        ):
            self.assertEqual(_prepare_python_dependencies(read_only=True), 2)
        bootstrap.assert_not_called()
        prompt.assert_not_called()
        self.assertIn("./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run", output.getvalue())

    def test_candidate_decline_or_drift_stops_package_install_after_refresh(self):
        for decline, target_drift, candidate_drift in ((True, False, False), (False, True, False), (False, False, True)):
            commands = []
            candidate_calls = 0

            def run(command, **kwargs):
                nonlocal candidate_calls
                commands.append(command)
                if command[0] == "apt-cache":
                    candidate_calls += 1
                    version = "2" if candidate_drift and candidate_calls > 1 else "1"
                    return subprocess.CompletedProcess(command, 0, f" Candidate: {version}\n", "")
                if command[0] == "dpkg-query":
                    return subprocess.CompletedProcess(command, 1, "", "")
                return subprocess.CompletedProcess(command, 0, "", "")

            manager = AptHostPackageManager(Mock(run_text=Mock(side_effect=run)),
                                            candidate_consent=lambda _: not decline,
                                            target_snapshot=Mock(side_effect=("target-a", "target-b" if target_drift else "target-a")))
            with self.assertRaises(RuntimeError):
                manager.install(("jq",))
            self.assertTrue(any("update" in command for command in commands))
            self.assertFalse(any("install" in command for command in commands))

    def test_composed_candidate_snapshot_requalifies_capacity_and_assets(self):
        from dataclasses import replace
        from tiny_swarm_world.infrastructure.composition_native_preparation import _prerequisite_snapshot
        inspector = Mock(inspect=Mock(return_value=QUALIFIED))
        with patch("tiny_swarm_world.infrastructure.composition_native_preparation.validate_preparation_paths", return_value=("lock-a",)) as paths:
            initial = _prerequisite_snapshot(inspector, ROOT, "service-access")
            inspector.inspect.return_value = replace(QUALIFIED, memory_bytes=1)
            with self.assertRaisesRegex(RuntimeError, "prerequisites changed"):
                _prerequisite_snapshot(inspector, ROOT, "service-access")
            inspector.inspect.return_value = QUALIFIED
            paths.return_value = ("lock-b",)
            self.assertNotEqual(initial, _prerequisite_snapshot(inspector, ROOT, "service-access"))

    def test_python_consent_fingerprint_drift_stops_bootstrap(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            patch.dict(os.environ, {"TSW_NATIVE_LINUX_VENV": str(Path(directory) / "not-prepared")}),
            patch("tiny_swarm_world.infrastructure.composition_installation._python_imports_available", return_value=False),
            patch("tiny_swarm_world.prepare_linux._validate_mutation_paths", side_effect=(("a",), ("b",))),
            patch("tiny_swarm_world.infrastructure.composition_installation.detect_host_runtime", return_value=HostRuntime("native_linux", "fixture")),
            patch("tiny_swarm_world.infrastructure.composition_installation.ensure_python_environment") as bootstrap,
            patch("tiny_swarm_world.prepare_linux.record_python_preparation") as evidence,
            patch("builtins.input", return_value="yes"),
            redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(_prepare_python_dependencies(read_only=False), 1)
        bootstrap.assert_not_called()
        self.assertEqual(evidence.call_args.args, ("failed",))

    def test_changed_supported_release_needs_new_consent(self):
        from dataclasses import replace
        service = NativePreparationService(Mock(inspect=Mock(side_effect=(QUALIFIED, replace(QUALIFIED, version_id="26.04")))),
                                           Mock(missing=Mock(return_value=("incus",))), prerequisites_only=True)
        with self.assertRaisesRegex(ValueError, "target"):
            service.apply(service.plan())


if __name__ == "__main__":
    unittest.main()
