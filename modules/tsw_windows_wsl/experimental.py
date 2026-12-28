"""Opt-in WSL2 host checks for the reviewed Classic service-access experiment."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from uuid import uuid4

from tiny_swarm_world.__main__ import cli
from tiny_swarm_world.application.ports.host import PortHostPreparation
from tiny_swarm_world.application.services.platform.host.prepare_host import (
    HostPreparationAdapterFactory, HostPreparationService,
)
from .setup_credentials import setup_credentials
from tiny_swarm_world.domain.host_environment import HostEnvironmentKind
from tiny_swarm_world.domain.preflight import HostPreparationResult, HostPreparationStatus, LiveConsent
from tiny_swarm_world.infrastructure.adapters.preflight.stdio_bridge import PLATFORM_PORTS, stdio_ready
from tiny_swarm_world.infrastructure.composition_platform import build_host_environment_detector
from tiny_swarm_world.infrastructure.composition_setup import setup_host_factory
from tiny_swarm_world.infrastructure.project_paths import default_project_paths

from .access import binding

PORTS = PLATFORM_PORTS


def inspect_bridge() -> bool:
    root = default_project_paths().repository_root
    manifest = root / ".tiny-swarm-world/wsl-host-binding/host-bindings.json"
    if os.environ.get("TSW_HOST_BINDINGS_PATH") != str(manifest):
        return False
    binding.verify(manifest.parent, os.environ["WSL_DISTRO_NAME"])
    return stdio_ready(root, PORTS)


class ExperimentalHost(PortHostPreparation):
    def prepare(self) -> HostPreparationResult:
        return self._check("prepare")

    def verify(self) -> HostPreparationResult:
        return self._check("verify")

    def cleanup(self) -> HostPreparationResult:
        return HostPreparationResult("cleanup", "wsl2", HostPreparationStatus.BLOCKED,
                                     "Experimental verification owns no Windows resources.")

    def _check(self, operation: str) -> HostPreparationResult:
        try:
            verified = inspect_bridge()
        except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            verified = False
        return HostPreparationResult(
            operation, "wsl2", HostPreparationStatus.SUCCESS if verified else HostPreparationStatus.BLOCKED,
            "Windows bridge verified." if verified else "Windows bridge evidence unavailable or inconsistent.",
            verified=verified,
        )


class WslHostService(HostPreparationService):
    """Report the actual dispatch outcome without inventory or exception text."""

    def __init__(self, consent: LiveConsent):
        super().__init__(build_host_environment_detector(), {
            HostEnvironmentKind.WSL2: HostPreparationAdapterFactory(ExperimentalHost),
        }, consent)
        self.check_id = uuid4().hex

    def prepare(self) -> HostPreparationResult:
        return self._reported("prepare", super().prepare)

    def verify(self) -> HostPreparationResult:
        return self._reported("verify", super().verify)

    def _reported(self, operation, run) -> HostPreparationResult:
        try:
            result = run()
        except Exception:
            result = HostPreparationResult(operation, "unknown", HostPreparationStatus.BLOCKED,
                                           "Host dispatch failed.", evidence={"reason": "dispatch_error"})
        reason = result.evidence.get("reason")
        if reason not in ("live_consent_missing", "dispatch_error"):
            if result.host_environment != HostEnvironmentKind.WSL2.value:
                reason = "unsupported_host"
            else:
                reason = "bridge_verified" if result.succeeded else "bridge_unverified"
        print(json.dumps(dict(check_id=self.check_id, operation=operation,
                              environment=result.host_environment, status=result.status.value,
                              reason=reason)), file=sys.stderr, flush=True)
        return result


def experimental_host(consent: LiveConsent) -> WslHostService:
    return WslHostService(consent)


def main(argv: list[str]) -> None:
    if argv[:2] != ["--live", "--approve-live"] or argv[2:] not in ([], ["--recover"]):
        raise SystemExit("Expected --live --approve-live [--recover]")
    with setup_credentials():
        token = setup_host_factory.set(experimental_host)
        try:
            cli(["setup", "run", *argv, "--service-profile", "service-access"])
        finally:
            setup_host_factory.reset(token)


if __name__ == "__main__":
    main(sys.argv[1:])
