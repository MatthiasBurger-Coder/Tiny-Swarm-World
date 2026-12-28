"""Gateway for executing bounded shell operations in managed LXC nodes."""

from __future__ import annotations

from tiny_swarm_world.application.ports.clients.port_swarm_stack_runtime import SwarmRuntimeError
from tiny_swarm_world.application.ports.operation_result import OperationFailure
from tiny_swarm_world.infrastructure.adapters.exceptions.operation_failure_mapping import process_failure
from tiny_swarm_world.infrastructure.process import ProcessLaunchError

import subprocess
import time
from collections.abc import Callable
from logging import Logger

from tiny_swarm_world.domain.node_provider import ManagedLxcBackend
from tiny_swarm_world.infrastructure.adapters.clients.lxc.command.backend_cli import backend_cli
from tiny_swarm_world.infrastructure.adapters.clients.lxc.command.diagnostics import (
    exit_255_diagnostic,
    is_transient_manager_shell_failure,
)
from tiny_swarm_world.infrastructure.process.runner import redact_process_payload
from tiny_swarm_world.infrastructure.process import (
    ProcessRunner,
    ProcessTimeoutError,
    SubprocessProcessRunner,
)


_MAX_ATTEMPTS = 3
_RETRY_DELAYS_SECONDS = (0.5, 1.0)

CommandRunner = Callable[..., subprocess.CompletedProcess[str]]
Sleeper = Callable[[float], None]


class LxcManagerShellGateway:
    """Execute manager and node shell commands through Incus or LXD."""

    def __init__(
        self,
        *,
        backend: ManagedLxcBackend,
        manager_node: str,
        timeout_seconds: int,
        logger: Logger,
        process_runner: ProcessRunner | None = None,
    ) -> None:
        self.backend = backend
        self.manager_node = manager_node
        self.timeout_seconds = timeout_seconds
        self.logger = logger
        self.process_runner = process_runner or SubprocessProcessRunner()

    def run_manager_shell(
        self,
        script: str,
        *,
        check: bool = True,
        input_text: str | None = None,
        timeout_seconds: int | None = None,
        run: CommandRunner | None = None,
        sleep: Sleeper | None = None,
        retry_safe: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        """Run a command on the configured manager node."""

        return self.run_node_shell(
            self.manager_node,
            script,
            check=check,
            input_text=input_text,
            timeout_seconds=timeout_seconds,
            run=run,
            sleep=sleep,
            retry_safe=retry_safe,
        )

    def run_node_shell(
        self,
        node_name: str,
        script: str,
        *,
        check: bool = True,
        input_text: str | None = None,
        timeout_seconds: int | None = None,
        run: CommandRunner | None = None,
        sleep: Sleeper | None = None,
        retry_safe: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        """Run a command on an LXC node with bounded retry behavior."""

        sleeper = sleep or time.sleep
        shell_target = "manager" if node_name == self.manager_node else "node"
        self.logger.info(
            "Running LXC %s shell operation node=%s script=%s",
            shell_target,
            node_name,
            redact_process_payload(script),
        )
        timeout = timeout_seconds or self.timeout_seconds
        shell_scope = "manager_shell" if node_name == self.manager_node else "node_shell"
        result: subprocess.CompletedProcess[str] | None = None
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            result = self._run_once(
                run,
                node_name,
                script,
                input_text=input_text,
                timeout=timeout,
            )
            self._log_result(shell_scope, node_name, result)
            if result.returncode == 255:
                self.logger.warning(
                    "lxc_swarm_runtime %s exit=255 attempt=%s diagnostic=%s",
                    shell_scope, attempt, exit_255_diagnostic(result),
                )
            if not retry_safe or not self._retry_if_needed(result, attempt, node_name, sleeper):
                break
        if result is None:
            raise SwarmRuntimeError(OperationFailure.for_cause("swarm.execute", "lxc_gateway", "unexpected_failure"))
        if check and result.returncode != 0:
            raise SwarmRuntimeError(OperationFailure.for_cause("swarm.execute", "lxc_gateway", "process_exit_failed"), exit_code=result.returncode)
        return result

    def _run_once(
        self,
        runner: CommandRunner | None,
        node_name: str,
        script: str,
        *,
        input_text: str | None,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]:
        try:
            command = [backend_cli(self.backend), "exec", node_name, "--", "sh", "-lc", script]
            if runner is None:
                return self.process_runner.run_text(
                    command,
                    input=input_text,
                    capture_output=True,
                    check=False,
                    shell=False,
                    timeout=timeout,
                )
            return runner(
                command,
                input=input_text,
                capture_output=True,
                text=True,
                check=False,
                shell=False,
                timeout=timeout,
            )
        except (ProcessTimeoutError, ProcessLaunchError, subprocess.TimeoutExpired, OSError) as exc:
            raise SwarmRuntimeError(process_failure(exc, "swarm.execute", "lxc_gateway")) from None

    def _log_result(
        self,
        shell_scope: str,
        node_name: str,
        result: subprocess.CompletedProcess[str],
    ) -> None:
        log = self.logger.warning if result.returncode != 0 else self.logger.info
        log(
            "lxc_swarm_runtime %s_result returncode=%s node=%s stdout=%s stderr=%s",
            shell_scope,
            result.returncode,
            node_name,
            redact_process_payload(result.stdout),
            redact_process_payload(result.stderr),
        )

    def _retry_if_needed(
        self,
        result: subprocess.CompletedProcess[str],
        attempt: int,
        node_name: str,
        sleeper: Sleeper,
    ) -> bool:
        if not is_transient_manager_shell_failure(result) or attempt >= _MAX_ATTEMPTS:
            return False
        delay_seconds = _RETRY_DELAYS_SECONDS[
            min(attempt - 1, len(_RETRY_DELAYS_SECONDS) - 1)
        ]
        self.logger.warning(
            "Retrying transient LXC node shell operation after Incus child PID failure "
            "node=%s attempt=%s next_attempt=%s delay_seconds=%s",
            node_name,
            attempt,
            attempt + 1,
            delay_seconds,
        )
        sleeper(delay_seconds)
        return True
