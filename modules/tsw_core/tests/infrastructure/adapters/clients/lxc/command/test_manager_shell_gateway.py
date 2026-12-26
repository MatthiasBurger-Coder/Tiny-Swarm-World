import subprocess
import unittest
from unittest.mock import Mock

from tiny_swarm_world.domain.node_provider import ManagedLxcBackend
from tiny_swarm_world.infrastructure.adapters.clients.lxc.command.manager_shell_gateway import (
    LxcManagerShellGateway,
)


class TestLxcManagerShellGateway(unittest.TestCase):
    def setUp(self):
        self.logger = Mock()
        self.gateway = LxcManagerShellGateway(
            backend=ManagedLxcBackend.INCUS,
            manager_node="swarm-manager",
            timeout_seconds=30,
            logger=self.logger,
        )

    def test_run_manager_shell_uses_backend_cli_and_manager_node(self):
        run = Mock(
            return_value=subprocess.CompletedProcess(
                [], 0, stdout="ok", stderr=""
            )
        )

        result = self.gateway.run_manager_shell("printf ok", run=run)

        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            run.call_args.args[0],
            ["incus", "exec", "swarm-manager", "--", "sh", "-lc", "printf ok"],
        )
        run.assert_called_once_with(
            ["incus", "exec", "swarm-manager", "--", "sh", "-lc", "printf ok"],
            input=None,
            capture_output=True,
            text=True,
            check=False,
            shell=False,
            timeout=30,
        )

    def test_run_manager_shell_uses_injected_process_runner_by_default(self):
        process_runner = Mock()
        process_runner.run_text.return_value = subprocess.CompletedProcess(
            [], 0, stdout="ok", stderr=""
        )
        gateway = LxcManagerShellGateway(
            backend=ManagedLxcBackend.INCUS,
            manager_node="swarm-manager",
            timeout_seconds=30,
            logger=self.logger,
            process_runner=process_runner,
        )

        result = gateway.run_manager_shell("printf ok")

        self.assertEqual(result.returncode, 0)
        process_runner.run_text.assert_called_once_with(
            ["incus", "exec", "swarm-manager", "--", "sh", "-lc", "printf ok"],
            input=None,
            capture_output=True,
            check=False,
            shell=False,
            timeout=30,
        )

    def test_run_node_shell_retries_transient_failure_only_when_explicitly_safe(self):
        transient = subprocess.CompletedProcess(
            [],
            255,
            stdout="",
            stderr="Failed to retrieve PID of executing child process",
        )
        success = subprocess.CompletedProcess([], 0, stdout="ok", stderr="")
        run = Mock(side_effect=(transient, success))
        sleep = Mock()

        result = self.gateway.run_node_shell(
            "swarm-worker-1",
            "true",
            check=True,
            run=run,
            sleep=sleep,
            retry_safe=True,
        )

        self.assertEqual(result, success)
        self.assertEqual(run.call_count, 2)
        sleep.assert_called_once_with(0.5)

    def test_run_node_shell_does_not_retry_mutating_command(self):
        transient = subprocess.CompletedProcess(
            [], 255, stdout="", stderr="Failed to retrieve PID of executing child process",
        )
        run = Mock(return_value=transient)
        sleep = Mock()

        with self.assertRaisesRegex(RuntimeError, "exit code 255"):
            self.gateway.run_node_shell(
                "swarm-manager", "docker stack deploy example", run=run, sleep=sleep,
            )

        run.assert_called_once()
        sleep.assert_not_called()

    def test_retry_safe_does_not_retry_unclassified_exit_255(self):
        run = Mock(return_value=subprocess.CompletedProcess([], 255, stdout="", stderr="unknown failure"))
        sleep = Mock()
        with self.assertRaisesRegex(RuntimeError, "exit code 255"):
            self.gateway.run_node_shell("swarm-manager", "asset transfer", run=run, sleep=sleep, retry_safe=True)
        run.assert_called_once()
        sleep.assert_not_called()

    def test_exit_255_diagnostics_never_log_the_raw_error_or_enable_replay(self):
        for text, expected in (("broken pipe", "broken_pipe"), ("connection reset by peer", "connection_reset"),
                               ("i/o timeout", "io_timeout"), ("context deadline exceeded", "deadline"),
                               ("websocket: close", "websocket_close"), ("permission denied", "permission_denied"),
                               ("misc", "unclassified"), ("Failed to retrieve PID of executing child process", "child_pid")):
            with self.subTest(category=expected):
                run = Mock(return_value=subprocess.CompletedProcess([], 255, stdout="", stderr=text + " private-data"))
                with self.assertRaisesRegex(RuntimeError, "exit code 255"):
                    self.gateway.run_manager_shell("private-script", run=run)
                run.assert_called_once()
                self.assertEqual(self.logger.warning.call_args.args[-1], expected)
                self.assertNotIn("private-", str(self.logger.mock_calls))

    def test_run_node_shell_raises_for_failed_checked_command(self):
        run = Mock(
            return_value=subprocess.CompletedProcess(
                [], 17, stdout="", stderr="failure"
            )
        )

        with self.assertRaisesRegex(RuntimeError, "exit code 17"):
            self.gateway.run_node_shell("swarm-worker-1", "false", run=run)

    def test_run_node_shell_rejects_timeout(self):
        run = Mock(side_effect=subprocess.TimeoutExpired("incus", 30))

        with self.assertRaisesRegex(RuntimeError, "timed out"):
            self.gateway.run_node_shell("swarm-worker-1", "true", run=run)
