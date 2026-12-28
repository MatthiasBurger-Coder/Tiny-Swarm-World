"""Operator entry point for separate native Linux host preparation."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from tiny_swarm_world.application.ports.native_preparation import HostPackagePreparationFailure
from tiny_swarm_world.infrastructure.composition_installation import PythonPackageError

from tiny_swarm_world.infrastructure.composition_native_preparation import (
    build_native_preparation_evidence_writer,
    build_native_preparation_service,
    guided_preview,
    report_pending,
    report_standalone_next,
    record_python_preparation,
    package_preparation_observation,
    run_incus_preparation,
    run_network_preparation,
)



def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare native Ubuntu 24.04/26.04 package/Python prerequisites, separately from services.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preflight", action="store_true", help="Validate without changing the host.")
    mode.add_argument("--dry-run", action="store_true", help="Show the package plan without changing the host.")
    parser.add_argument(
        "--service-profile",
        choices=("default", "service-access"),
        default="service-access",
        help="Select the supported host dependency profile.",
    )
    args = parser.parse_args(argv)

    service = build_native_preparation_service(Path.cwd(), service_profile=args.service_profile, prerequisites_only=True)
    try:
        plan = service.plan()
    except (OSError, RuntimeError, ValueError):
        print("ERROR: Native preparation inventory failed; inspect host package tools.", file=sys.stderr)
        return 1
    evidence = build_native_preparation_evidence_writer(service_profile=args.service_profile)
    if _checkpoint_blocked(evidence, plan):
        _prepare_remaining(read_only=True, service_profile=args.service_profile)
        return 2
    if plan.failures:
        for failure in plan.failures:
            print(f"BLOCKED: {failure}", file=sys.stderr)
        print("No host packages were changed.", file=sys.stderr)
        return 1
    read_only = args.preflight or args.dry_run
    if not read_only or guided_preview():
        try:
            path_identity = _validate_mutation_paths(is_wsl=plan.facts.is_wsl)
        except (OSError, RuntimeError):
            print("BLOCKED: Use an ordinary account, complete trusted release and owned Linux-native checkout/venv. Next: ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run", file=sys.stderr)
            return 2
    print(f"Ubuntu {plan.facts.version_id} x86_64 prerequisite preflight passed (WSL2={plan.facts.is_wsl}).")
    if not plan.missing_packages:
        print("Host packages are already prepared; no changes needed.")
        return _prepare_remaining(read_only=read_only, service_profile=args.service_profile)
    print("Missing host packages: " + ", ".join(plan.missing_packages))
    if read_only:
        if guided_preview():
            return report_pending("Host packages are missing. No host packages were changed.")
        print("No host packages were changed.")
        _prepare_python_dependencies(read_only=True)
        return 2

    try:
        answer = input("Refresh APT indexes, then review exact package candidates? Type 'yes' to continue: ")
    except EOFError:
        answer = ""
    except KeyboardInterrupt:
        print("\nPreparation interrupted before package installation.", file=sys.stderr)
        return 130
    if answer != "yes":
        print("Preparation cancelled; no host packages were changed.")
        return 2

    try:
        if _validate_mutation_paths(is_wsl=plan.facts.is_wsl) != path_identity:
            raise RuntimeError("Release assets changed.")
    except (OSError, RuntimeError):
        print("BLOCKED: Release/path changed after consent. Next: ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run", file=sys.stderr)
        return 2
    try:
        started_path = evidence.write(
            platform_release=plan.facts.version_id,
            status="started",
            planned=plan.missing_packages,
            added=(),
            uncertain=plan.missing_packages,
            stage="package_install_pending",
            observation=package_preparation_observation(plan.facts, plan.missing_packages),
        )
    except OSError:
        print("ERROR: Protected local evidence cannot be written; check owner and mode 0700 of Tiny Swarm World state directories. No host packages were changed.", file=sys.stderr)
        return 1
    print(f"Preparation started; evidence: {started_path}")
    try:
        added = service.apply(plan)
    except (OSError, RuntimeError, ValueError, KeyboardInterrupt) as error:
        failed_stage, failure_exit = _package_failure_context(error)
        # Inventory after a failed APT invocation distinguishes confirmed
        # additions from packages whose state remains uncertain.
        try:
            after = service.plan()
            failure_observation = package_preparation_observation(after.facts, after.missing_packages)
            added = tuple(
                item for item in plan.missing_packages if item not in after.missing_packages
            )
            uncertain = tuple(
                item for item in plan.missing_packages if item in after.missing_packages
            )
        except (OSError, RuntimeError, ValueError):
            added, uncertain = (), plan.missing_packages
            failure_observation = "unknown"
        try:
            path = evidence.write(
                platform_release=plan.facts.version_id,
                status="interrupted" if isinstance(error, KeyboardInterrupt) else "failed",
                planned=plan.missing_packages,
                added=added,
                uncertain=uncertain,
                stage=failed_stage, exit_code=failure_exit, observation=failure_observation,
                cause="interrupted" if failure_exit == 130 else "package_preparation_failed",
            )
        except OSError:
            print("ERROR: Package preparation failed and local evidence could not be written.", file=sys.stderr)
            return {124: 124, 130: 130}.get(failure_exit, 1)
        print(f"ERROR: Package preparation stopped at stage {failed_stage}. Inspect APT connectivity/locks; package indexes may have changed. Next: ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run", file=sys.stderr)
        print(f"Evidence: {path}", file=sys.stderr)
        return {124: 124, 130: 130}.get(failure_exit, 1)
    try:
        path = evidence.write(
            platform_release=plan.facts.version_id,
            status="succeeded",
            planned=plan.missing_packages,
            added=added,
            uncertain=(),
            stage="package_verify",
            observation=package_preparation_observation(plan.facts, ()),
        )
    except OSError:
        print("ERROR: Packages were installed but local evidence could not be written; verify the host before retrying.", file=sys.stderr)
        return 1
    print("Native host package preparation completed.")
    print(f"Evidence: {path}")
    return _prepare_remaining(read_only=False, service_profile=args.service_profile)


def _checkpoint_blocked(evidence, plan) -> bool:
    try:
        for capability in ("packages", "python", "incus", "network"):
            evidence.validate(platform_release=plan.facts.version_id, capability=capability)
    except OSError:
        print("Observed missing host packages: " + ", ".join(plan.missing_packages))
        print("BLOCKED: Bootstrap checkpoint is stale, corrupt or foreign. Preserve it for review. Next: ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run", file=sys.stderr)
        return True
    return False


def _package_failure_context(error: BaseException) -> tuple[str, int]:
    if isinstance(error, HostPackagePreparationFailure):
        return error.stage, error.exit_code
    return "package_install_or_verify", 130 if isinstance(error, KeyboardInterrupt) else 1


def _prepare_remaining(*, read_only: bool, service_profile: str) -> int:
    result = _prepare_python_dependencies(read_only=read_only, service_profile=service_profile)
    if result:
        return result
    result = run_incus_preparation(read_only=read_only, service_profile=service_profile)
    if result:
        return result
    result = run_network_preparation(read_only=read_only, service_profile=service_profile)
    if result == 0:
        print("Linux preparation ready; services are not verified.")
        report_standalone_next("./modules/tsw_native_linux/boostrap/install.sh", "--service-profile", service_profile,
                               checkout=Path.cwd())
    return result


def _python_readiness(prepared_python: Path) -> tuple[bool, bool]:
    """Return readiness and whether managed WSL stages require the checkout interpreter."""
    from tiny_swarm_world.infrastructure import composition_installation as installer

    env = os.environ
    binding = Path.cwd() / ".tiny-swarm-world/wsl-host-binding/host-bindings.json"
    require_venv = (env.get("TSW_HOST_BINDINGS_PATH") == str(binding)
                    and installer.detect_host_runtime(env).name == "wsl2")
    if not require_venv and installer._python_imports_available(sys.executable, env):
        return True, False
    if not prepared_python.is_file():
        return False, require_venv
    _validate_mutation_paths(is_wsl=installer.detect_host_runtime(env).name == "wsl2")
    return installer._python_imports_available(prepared_python.as_posix(), env), require_venv


def _prepare_python_dependencies(*, read_only: bool, service_profile: str = "service-access") -> int:
    from tiny_swarm_world.infrastructure import composition_installation as installer

    env = os.environ
    paths = installer._paths_from_env(env, Path.cwd())
    prepared_python = paths.native_linux_venv / "bin" / "python"
    try:
        ready, require_venv = _python_readiness(prepared_python)
    except (installer.InstallerError, OSError, RuntimeError):
        print("BLOCKED: Python probe failed or timed out. Next: ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run", file=sys.stderr)
        return 2
    if ready:
        print("Python dependencies are already prepared; services are not verified.")
        report_standalone_next("./modules/tsw_native_linux/boostrap/prepare_linux.sh", "--preflight")
        return 0
    print("The checkout Python environment needs preparation." if require_venv else
          "Python dependencies are missing from the system interpreter and prepared venv.")
    if read_only:
        return report_pending("No Python environment was changed.")
    try:
        runtime = installer.detect_host_runtime(env)
        identity = _validate_mutation_paths(is_wsl=runtime.name == "wsl2")
    except (OSError, RuntimeError):
        print("BLOCKED: Python target is unsafe. Next: ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run", file=sys.stderr)
        return 2
    try:
        answer = input("Prepare the local Python environment? Type 'yes' to continue: ")
    except EOFError:
        answer = ""
    except KeyboardInterrupt:
        print("\nPython preparation interrupted before bootstrap.", file=sys.stderr)
        return 130
    if answer != "yes":
        print("Python preparation cancelled; rerun ./modules/tsw_native_linux/boostrap/prepare_linux.sh before installing.")
        return 2
    python_evidence = build_native_preparation_evidence_writer(service_profile=service_profile)
    try:
        if _validate_mutation_paths(is_wsl=runtime.name == "wsl2") != identity:
            raise RuntimeError("Python release assets changed after consent.")
        print(f"Python preparation evidence: {record_python_preparation('started', writer=python_evidence)}")
        python_bin = installer.ensure_python_environment(runtime, paths, env, require_venv=require_venv)
        if require_venv and python_bin != prepared_python.as_posix():
            raise installer.InstallerError("Preparation did not return the required checkout interpreter.")
        if not installer._python_imports_available(python_bin, env):
            raise installer.InstallerError("Prepared Python dependencies are not importable.")
        record_python_preparation("succeeded", writer=python_evidence)
    except KeyboardInterrupt:
        _record_python_failure("interrupted", python_evidence)
        print("PARTIAL: Python preparation interrupted. Next: ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run", file=sys.stderr)
        return 130
    except (OSError, RuntimeError) as error:
        _record_python_failure("failed", python_evidence)
        _report_python_failure(error)
        return 1
    print("Local Python dependencies are prepared; Incus/network readiness and services are not verified.")
    return 0


def _report_python_failure(error: BaseException) -> None:
    message = str(error) if isinstance(error, PythonPackageError) else (
        "Python preparation failed; inspect the local venv and rerun "
        "./modules/tsw_native_linux/boostrap/prepare_linux.sh."
    )
    print(f"ERROR: {message}", file=sys.stderr)


def _validate_mutation_paths(*, is_wsl: bool) -> tuple[str, ...]:
    from tiny_swarm_world.infrastructure.composition_native_preparation import validate_preparation_paths

    return validate_preparation_paths(Path.cwd(), is_wsl=is_wsl)


def _record_python_failure(status: str, writer=None) -> None:
    try:
        record_python_preparation(status, writer=writer)
    except OSError:
        print("PARTIAL: Python preparation stopped and evidence write failed. Next: ./modules/tsw_native_linux/boostrap/prepare_linux.sh --dry-run", file=sys.stderr)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
