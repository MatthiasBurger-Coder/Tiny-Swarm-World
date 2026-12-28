"""Project the live stdio proof onto the shared preflight port."""
from collections.abc import Sequence
from pathlib import Path

from tiny_swarm_world.domain.host_environment import WindowsWslBridgeStatus
from tiny_swarm_world.infrastructure.adapters.preflight.stdio_bridge import SOCKET_PATH, stdio_ready


def windows_wsl_bridge_status(root: Path, expected_ports: Sequence[int]) -> WindowsWslBridgeStatus:
    expected = tuple(expected_ports)
    prepared = stdio_ready(root, expected)
    reason = "prepared" if prepared else "stdio_unverified"
    if not prepared and not (root / SOCKET_PATH).exists():
        reason = "state_missing"
    return WindowsWslBridgeStatus(
        prepared=prepared,
        reason=reason,
        state_path=SOCKET_PATH.as_posix(),
        expected_ports=expected,
        mapped_ports=expected if prepared else (),
        missing_ports=() if prepared else expected,
    )
