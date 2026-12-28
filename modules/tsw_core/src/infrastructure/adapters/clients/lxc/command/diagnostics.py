"""Shared diagnostics for LXC command adapters."""

from __future__ import annotations

import re
from typing import Protocol


_INCUS_CHILD_PID_FAILURE = "Failed to retrieve PID of executing child process"


class CommandDiagnostic(Protocol):
    """Minimal output needed to classify retryable Incus child failures."""

    @property
    def returncode(self) -> int: ...

    @property
    def stderr(self) -> str: ...


_SENSITIVE_LOG_ASSIGNMENT_PATTERN = re.compile(
    r"\b([A-Za-z0-9_]*(?:PASSWORD|TOKEN|SECRET|KEY)[A-Za-z0-9_]*)="
    r"(?:'[^']*'|\"[^\"]*\"|\S+)",
    re.IGNORECASE,
)
_SENSITIVE_BEARER_PATTERN = re.compile(
    r"(authorization:\s*bearer\s+)\S+",
    re.IGNORECASE,
)
_SENSITIVE_TOKEN_PARAMETER_PATTERN = re.compile(
    r"\b(token:)[^\s'\"]+",
    re.IGNORECASE,
)


def is_transient_incus_child_process_failure(result: CommandDiagnostic) -> bool:
    """Return whether Incus failed to retrieve the executing child PID."""

    return result.returncode == 255 and _INCUS_CHILD_PID_FAILURE in result.stderr


def is_transient_manager_shell_failure(result: CommandDiagnostic) -> bool:
    """Return whether an LXC manager-shell result is safe to retry."""

    return is_transient_incus_child_process_failure(result)


def exit_255_diagnostic(result: CommandDiagnostic) -> str:
    """Classify stderr for observation only. This never grants a transport retry."""
    if is_transient_incus_child_process_failure(result):
        return "child_pid"
    text = result.stderr.lower()
    for marker, category in (
        ("connection reset by peer", "connection_reset"),
        ("broken pipe", "broken_pipe"),
        ("context deadline exceeded", "deadline"),
        ("i/o timeout", "io_timeout"),
        ("websocket: close", "websocket_close"),
        ("permission denied", "permission_denied"),
    ):
        if marker in text:
            return category
    return "unclassified" if text else "empty"


def safe_log_text(value: str, limit: int = 500) -> str:
    """Collapse, redact, and bound command output before it reaches logs."""

    collapsed = " ".join(value.split())
    collapsed = _SENSITIVE_LOG_ASSIGNMENT_PATTERN.sub(r"\1=***", collapsed)
    collapsed = _SENSITIVE_BEARER_PATTERN.sub(r"\1***", collapsed)
    collapsed = _SENSITIVE_TOKEN_PARAMETER_PATTERN.sub(r"\1***", collapsed)
    if len(collapsed) <= limit:
        return collapsed
    return f"{collapsed[:limit]}..."


def command_failed(result: object) -> bool:
    """Return whether a command result represents a timeout or failure."""

    return bool(getattr(result, "timed_out", False)) or getattr(result, "returncode", 0) != 0


# Compatibility aliases for adapters that still use the old private names.
_is_transient_manager_shell_failure = is_transient_manager_shell_failure
_safe_log_text = safe_log_text
