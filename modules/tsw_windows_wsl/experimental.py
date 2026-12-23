"""Opt-in WSL2 host checks for the reviewed Classic service-access experiment."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from tiny_swarm_world.__main__ import cli
from tiny_swarm_world.application.ports.host import PortHostPreparation
from tiny_swarm_world.application.services.platform.host.prepare_host import (
    HostPreparationAdapterFactory, HostPreparationService,
)
from tiny_swarm_world.domain.configuration.configuration_contract import missing_traefik_secret_name_defaults
from tiny_swarm_world.domain.host_environment import HostEnvironmentKind
from tiny_swarm_world.domain.preflight import HostPreparationResult, HostPreparationStatus, LiveConsent
from tiny_swarm_world.infrastructure.adapters.host.windows_command_runner import WindowsCommandRunner
from tiny_swarm_world.infrastructure.adapters.network_preparation.windows import WindowsNetworkPreparation
from tiny_swarm_world.infrastructure.adapters.preflight.windows_wsl_bridge_state import (
    WINDOWS_WSL_BRIDGE_STATE, windows_wsl_bridge_status,
)
from tiny_swarm_world.infrastructure.composition_platform import build_host_environment_detector
from tiny_swarm_world.infrastructure.composition_setup import setup_host_factory
from tiny_swarm_world.infrastructure.project_paths import default_project_paths

from .access import binding

MANIFEST = binding.MEMBERS["host-bindings.json"]
FILES = {
    **{Path(name).name: value for name, value in binding.MEMBERS.items() if name.endswith(".ps1")},
    "ports.yaml": "80df9f74d029110c4464ffe73bdfeca3d7ae4a38f152ba7f7502ffae2aa8c9c1",
}
CONFIG = "tws-wsl-bridge.config.json"
PORTS = (80, 443, 8086, 10000, 10001, 10080, 10443, 11050, 11080, 12000, 13081, 13500,
         13501, 14001, 14080, 14081, 15090, 15300, 16080, 16081, 17080, 18080, 18081, 18082)


def digest(path: Path) -> str:
    if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
        raise ValueError("Unexpected link in bridge input")
    return sha256(path.read_bytes()).hexdigest()


expected_config = binding.config


def bundle_matches(directory: Path, distro: str, hashes: object) -> bool:
    config = directory / CONFIG
    expected = {**FILES, CONFIG: digest(config)}
    return (
        hashes == {name: value.upper() for name, value in expected.items()}
        and all(digest(directory / name) == value for name, value in FILES.items())
        and json.loads(config.read_text(encoding="utf-8-sig")) == expected_config(distro)
    )


def ready(inventory: dict, distro: str, address: str) -> bool:
    return (
        inventory.get("ownership") == "owned" and inventory.get("action") is None
        and inventory.get("blockers") == [] and inventory.get("distro") == distro
        and inventory.get("observed_address") == address
        and all(inventory.get(key) is True for key in ("bridge_ready", "agent_ready", "routing_ready"))
    )


def inspect_bridge(session_inventory: dict | None = None) -> bool:
    paths = default_project_paths()
    distro = os.environ["WSL_DISTRO_NAME"]
    manifest = Path(os.environ["TSW_HOST_BINDINGS_PATH"])
    if not distro or not manifest.is_absolute() or digest(manifest) != MANIFEST:
        return False
    binding.verify(manifest.parent, distro)
    bridge = WindowsNetworkPreparation(
        WindowsCommandRunner(executable="/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"),
        paths.repository_root, paths.config_root,
    )
    source = manifest.parent / "modules/tsw_windows_wsl/bootstrap"
    if bridge.binding.script != source / "tws-wsl-bridge.ps1" or bridge.binding.config != source / CONFIG:
        return False
    for name, value in FILES.items():
        if digest((paths.config_root if name == "ports.yaml" else source) / name) != value:
            return False
    config = bridge.binding.config
    if config.is_symlink() or json.loads(config.read_text(encoding="utf-8-sig")) != expected_config(distro):
        return False
    links = json.loads(subprocess.check_output(["/usr/sbin/ip", "-j", "-4", "addr"], timeout=5))
    if session_inventory is None:
        inventory = asyncio.run(bridge.inspect(links))
    else:
        addresses = [item["local"] for link in links if link.get("ifname") == "eth0"
                     for item in link.get("addr_info", ()) if item.get("family") == "inet"]
        if addresses != [session_inventory["observed_address"]]:
            return False
        inventory = session_inventory
    return verify_heartbeat(paths.repository_root, inventory, distro)


def verify_heartbeat(root: Path, inventory: dict, distro: str) -> bool:
    # Windows releases the inventory mutex before these reads. A service tick
    # can publish a pending heartbeat and then a new generation between them.
    for _ in range(2):
        status = windows_wsl_bridge_status(
            root, PORTS, state_path=WINDOWS_WSL_BRIDGE_STATE, reconcile_retry_attempts=4,
        )
        if not status.prepared or not ready(inventory, distro, status.current_wsl_ip):
            return False
        state = json.loads(WINDOWS_WSL_BRIDGE_STATE.read_text(encoding="utf-8-sig"))
        mappings = sorted((m["listenPort"], m["connectPort"]) for m in state["mappings"])
        if (mappings != [(p, p) for p in PORTS] or state["wslIp"] != status.current_wsl_ip
                or state["listenAddress"] != "127.0.0.1"
                or not bundle_matches(WINDOWS_WSL_BRIDGE_STATE.parent / "bundle", distro, state["bundleHashes"])):
            return False
        confirmed = state["agentStatus"] == "ready" and state["driftReasons"] == []
        if state["generatedAt"] == status.generated_at:
            return confirmed
        if not confirmed and not (
            state["agentStatus"] == "degraded" and state["driftReasons"] == ["reconcile_in_progress"]
        ):
            return False
    return False


class ExperimentalHost(PortHostPreparation):
    def prepare(self) -> HostPreparationResult:
        return self._check("prepare")

    def verify(self) -> HostPreparationResult:
        return self._check("verify")

    def cleanup(self) -> HostPreparationResult:
        return HostPreparationResult("cleanup", "wsl2", HostPreparationStatus.BLOCKED,
                                     "Experimental verification owns no Windows resources.")

    def _check(self, operation: str) -> HostPreparationResult:
        # The synchronous host port can run inside the setup event loop.
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                verified = pool.submit(inspect_bridge).result()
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
    # Direct CLI setup skips the installer's export of external Docker secret names.
    defaults = missing_traefik_secret_name_defaults(os.environ, empty_is_missing=True)
    previous = {key: os.environ.get(key) for key in defaults}
    token = setup_host_factory.set(experimental_host)
    try:
        os.environ.update(defaults)
        cli(["setup", "run", *argv, "--service-profile", "service-access"])
    finally:
        setup_host_factory.reset(token)
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


if __name__ == "__main__":
    main(sys.argv[1:])
