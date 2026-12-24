"""Synthetic guest reports. Never contact an Incus socket or invoke WSL."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from modules.tsw_windows_wsl import diagnostics


class DiagnosticTests(unittest.TestCase):
    @patch("modules.tsw_windows_wsl.recovery.inspect_creation")
    @patch.object(diagnostics, "output")
    @patch.object(diagnostics.Path, "is_socket", return_value=True)
    def test_nodes_require_committed_identity_and_active_service(self, _socket, output, inspect):
        checkpoint = SimpleNamespace(worker_uuids={}, intent=SimpleNamespace(node_name="manager"), instance_uuid="id")
        inspect.return_value = ("committed", checkpoint)
        self.assertEqual(diagnostics.linux_state("rev", False), ("committed", "unchecked"))
        output.assert_not_called()
        for uuid, status, expected in (("id", "Stopped", "startup"), ("other", "Running", "identity"),
                                       ("id", "Running", "running")):
            row = {"name": "manager", "status": status, "config": {"volatile.uuid": uuid}}
            output.return_value = json.dumps({"metadata": [row]})
            self.assertEqual(diagnostics.linux_state("rev", True), ("committed", expected))
        output.side_effect = PermissionError("password=secret")
        self.assertEqual(diagnostics.linux_state("rev", True), ("committed", "unavailable"))

    @patch("modules.tsw_windows_wsl.recovery.inspect_creation", side_effect=ValueError("token=secret"))
    def test_stale_recovery_is_blocked_without_node_access(self, _inspect):
        with patch.object(diagnostics, "node_state") as nodes:
            self.assertEqual(diagnostics.linux_state("rev", True), ("blocked", "unchecked"))
            nodes.assert_not_called()

    @patch.object(diagnostics.subprocess, "run")
    def test_failed_or_noisy_adapter_cannot_supply_a_verified_event(self, run):
        for rc, stdout, stderr in ((1, b"", b"secret"), (0, b"secret", b"event"), (0, b"", b"secret\nevent")):
            run.return_value = SimpleNamespace(returncode=rc, stdout=stdout, stderr=stderr)
            self.assertEqual(diagnostics.verification_event("id"), "")
            self.assertEqual(run.call_args.args[0][-1], "--check")
