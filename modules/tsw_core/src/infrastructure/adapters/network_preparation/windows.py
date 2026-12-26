"""Read-only WSL delegation. The Windows session owns the listener lifecycle."""
import asyncio
from pathlib import Path

from tiny_swarm_world.application.ports.network_preparation import NetworkPreparationFailure
from tiny_swarm_world.infrastructure.adapters.preflight.stdio_bridge import PLATFORM_PORTS, SOCKET_PATH, stdio_ready


class WindowsNetworkPreparation:
    def __init__(self, root: Path) -> None:
        self.root = root

    async def inspect(self) -> bool:
        if not (self.root / SOCKET_PATH).exists():
            return False
        if not await asyncio.to_thread(stdio_ready, self.root, PLATFORM_PORTS):
            raise NetworkPreparationFailure("Start the selected Windows session's stdio bridge and retry.")
        return True
