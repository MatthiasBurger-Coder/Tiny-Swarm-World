"""Live proof, registration and platform scope for WSL stdio listeners."""
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from tiny_swarm_world.infrastructure.adapters.preflight import stdio_bridge as bridge


class StdioBridgeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / bridge.SOCKET_PATH
        binding = self.path.parent / "wsl-host-binding/host-bindings.json"
        binding.parent.mkdir(parents=True)
        binding.write_text('{"version":1,"transport":"stdio","distro":"fixture"}')
        registration = "28683be6-e3a4-4e16-bdbe-c76fbcb6c5a6"
        self.enterContext(patch.dict(os.environ, {
            "WSL_DISTRO_NAME": "fixture", "TSW_WSL_REGISTRATION": "{" + registration + "}",
        }, clear=True))
        self.proof = dict(nonce="a" * 64, distro="fixture", revision="b" * 40,
                          registration=registration, ports=list(bridge.PLATFORM_PORTS), pid=42)
        listener = self.enterContext(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM))
        listener.bind(str(self.path))
        self.path.chmod(0o600)
        self.enterContext(patch.object(bridge, "run_process")).return_value.stdout = self.proof["revision"]
        self.enterContext(patch.object(bridge.secrets, "token_hex", return_value=self.proof["nonce"]))
        self.client = self.enterContext(patch.object(socket, "socket")).return_value.__enter__.return_value

    def test_management_challenges_only_its_registered_session_peer(self):
        management = self.root / "management-12345678"
        management.mkdir()
        peer = management.with_name(management.name + "-session")
        peer.mkdir()
        binding = management / ".tiny-swarm-world/wsl-host-binding"
        binding.mkdir(parents=True)
        binding.joinpath("host-bindings.json").write_text('{"version":1,"transport":"stdio","distro":"fixture"}')
        self.path.parent.rename(peer / ".tiny-swarm-world")
        path = peer / bridge.SOCKET_PATH
        path.parent.chmod(0o700)
        os.environ["TSW_WSL_SESSION_PEER"] = "1"
        with patch.object(Path, "cwd", return_value=management):
            self.client.recv.return_value = json.dumps(self.proof).encode() + b"\n"
            self.assertTrue(bridge.stdio_ready(management, (80,)))
            self.client.connect.assert_called_once_with(str(path))
            path.parent.chmod(0o755)
            self.assertFalse(bridge.stdio_ready(management, (80,)))
            path.parent.chmod(0o700)
            del os.environ["TSW_WSL_REGISTRATION"]
            self.assertFalse(bridge.stdio_ready(management, (80,)))

    def test_receives_one_fragmented_line(self):
        data = json.dumps(self.proof).encode() + b"\n"
        self.client.recv.side_effect = [data[:5], data[5:]]
        self.assertEqual(bridge.stdio_identity(self.root, (80,)), (self.proof["registration"], 42))
        self.client.sendall.assert_called_once_with(b"a" * 64 + b"\n")

    def test_rejects_replayed_or_incomplete_proof(self):
        for key, value in (("nonce", "old"), ("revision", "c" * 40), ("pid", True),
                           ("registration", "00000000-0000-0000-0000-000000000001"),
                           ("ports", [80]), ("distro", "other")):
            with self.subTest(key=key):
                self.client.recv.return_value = json.dumps({**self.proof, key: value}).encode() + b"\n"
                self.assertFalse(bridge.stdio_ready(self.root, (80,)))

    def test_rejects_invalid_framing(self):
        for data in (b"", b" " * 4096, b"{}\n{}\n", b"[]\n"):
            with self.subTest(length=len(data)):
                self.client.recv.return_value = data
                self.assertFalse(bridge.stdio_ready(self.root, (80,)))

    def test_does_not_connect_to_public_socket_or_authorize_unregistered_ports(self):
        self.assertFalse(bridge.stdio_ready(self.root, (54321,)))
        self.path.chmod(0o666)
        self.assertFalse(bridge.stdio_ready(self.root, (80,)))
        self.client.connect.assert_not_called()
