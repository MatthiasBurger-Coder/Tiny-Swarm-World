"""Challenge the checkout-local WSL relay over its private Unix socket."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import secrets
import socket
import stat
import subprocess
import time
from uuid import UUID

from tiny_swarm_world.infrastructure.host_bindings import windows_bridge_binding
from tiny_swarm_world.infrastructure.process.runner import run_process

SOCKET_PATH = Path(".tiny-swarm-world/stdio.sock")
PLATFORM_PORTS = (
    80, 443, 8086, 10000, 10001, 10080, 10443, 11050, 11080, 12000, 13081, 13500,
    13501, 14001, 14080, 14081, 15090, 15300, 16080, 16081, 17080, 18080, 18081, 18082,
)


def _challenge(path: Path, nonce: str) -> dict:
    response = bytearray()
    deadline = time.monotonic() + 5
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(5)
        client.connect(str(path))
        client.sendall((nonce + "\n").encode("ascii"))
        while len(response) < 4096:
            client.settimeout(deadline - time.monotonic())
            data = client.recv(4096 - len(response))
            if not data:
                break
            response.extend(data)
            if b"\n" in data:
                if response.count(b"\n") != 1 or not response.endswith(b"\n"):
                    break
                result = json.loads(response)
                if isinstance(result, dict):
                    return result
                break
    raise ValueError("Invalid stdio challenge response.")


def stdio_identity(root: Path, ports: tuple[int, ...]) -> tuple[str, int] | None:
    try:
        management = os.environ.get("TSW_WSL_MANAGEMENT_REVISION")
        if management and os.environ.get("TSW_REPOSITORY_ROOT") == str(root):
            root = Path.cwd()
        windows_bridge_binding(root)
        path = root / SOCKET_PATH
        if os.environ.get("TSW_WSL_SESSION_PEER") == "1":
            if root != Path.cwd() or not os.environ.get("TSW_WSL_REGISTRATION"):
                return None
            path = root.with_name(root.name + "-session") / SOCKET_PATH
            state = path.parent.stat()
            if path.resolve(strict=True) != path or state.st_uid != os.getuid() or state.st_mode & 0o077:
                return None
        info = path.lstat()
        if (not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077
                or not set(ports).issubset(PLATFORM_PORTS)):
            return None
        revision = run_process(
            ("git", "rev-parse", "--verify", "HEAD"), cwd=root, check=True,
            text=True, capture_output=True, timeout=5,
            env={key: value for key, value in os.environ.items() if not key.startswith("GIT_")},
        ).stdout.strip()
        if management and revision != management:
            return None
        nonce = secrets.token_hex(32)
        proof = _challenge(path, nonce)
        expected = os.environ.get("TSW_WSL_REGISTRATION")
        if (
            proof["nonce"] == nonce
            and proof["distro"] == os.environ["WSL_DISTRO_NAME"]
            and re.fullmatch("[0-9a-f]{40}", revision) is not None
            and proof["revision"] == revision
            and isinstance(proof["registration"], str) and UUID(proof["registration"]).int != 0
            and (expected is None or UUID(expected) == UUID(proof["registration"]))
            and proof["ports"] == list(PLATFORM_PORTS)
            and all(type(port) is int for port in proof["ports"])
            and type(proof["pid"]) is int and proof["pid"] > 0
        ):
            return proof["registration"], proof["pid"]
        return None
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return None


def stdio_ready(root: Path, ports: tuple[int, ...]) -> bool:
    return stdio_identity(root, ports) is not None
