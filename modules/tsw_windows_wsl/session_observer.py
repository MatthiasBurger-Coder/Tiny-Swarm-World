"""Owner-approved WSL transport for the two privileged session observations."""
from collections.abc import Sequence
from hashlib import sha256
import os
import re

from tiny_swarm_world.infrastructure.adapters.clients.lxc.command.node_command import (
    LxcNodeCommandResult, LxcNodeCommandRunner,
)
from tiny_swarm_world.infrastructure.adapters.clients.lxc.profile.command_policy import require_read_command
from tiny_swarm_world.infrastructure.adapters.network_preparation.trusted_process import PROBE

_SUDO = ("/usr/bin/sudo", "-n", "--")
_SS = ("/usr/bin/ss", "-H", "-O", "-ltnp")
_PYTHON = ("/usr/bin/python3", "-I", "-B", "-c")
_PROBE_DIGEST = "23d88bf06725317801b6be0b9e3edf564bf1b7b11b42b7048212f2f805294939"


def _root_read(command: tuple[str, ...]) -> tuple[str, ...]:
    require_read_command(command)
    if command == (*_SUDO, *_SS):
        return _SS
    # Core also checks all three canonical PIDs and their kernel limit.
    if (command[:-3] == (*_SUDO, *_PYTHON, PROBE)
            and sha256(PROBE.encode()).hexdigest() == _PROBE_DIGEST):
        return ("/usr/bin/python3", "-I", "-S", "-B", "-c", PROBE, *command[-3:])
    raise ValueError("Unapproved session observation")


class SessionObservationRunner:
    def __init__(self, delegate: LxcNodeCommandRunner, distro: str):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", distro):
            raise ValueError("Invalid session distribution")
        self.delegate = delegate
        self.distro = distro

    async def run(self, args: Sequence[str], timeout_seconds: float) -> LxcNodeCommandResult:
        command = tuple(args)
        if command[:1] == _SUDO[:1]:
            if os.environ.get("WSL_DISTRO_NAME") != self.distro:
                raise ValueError("Session distribution changed")
            command = (
                "/mnt/c/Windows/System32/wsl.exe", "--distribution", self.distro,
                "--user", "root", "--cd", "/", "--exec", "/usr/bin/env", "-i",
                "LC_ALL=C", "PATH=/usr/sbin:/usr/bin:/sbin:/bin", *_root_read(command),
            )
        return await self.delegate.run(command, timeout_seconds)
