"""Execute installer phase commands with bounded terminal and logging behavior."""

from __future__ import annotations

import shlex
from collections.abc import Mapping
from pathlib import Path

from tiny_swarm_world.application.ports.installation import InstallerError, InstallerOptions
from tiny_swarm_world.infrastructure.adapters.guided_setup_protocol import GuidedAuthenticationExit
from tiny_swarm_world.infrastructure.process.streaming import (
    BoundedProcessResult,
    run_bounded_process as _run_bounded_process,
)


# Authenticate on the PTY that will run setup. The recorder starts with echo
# disabled and logs output only. Restore echo after sudo returns successfully.
_RECORDED_AUTH = f"""trap 'exit {GuidedAuthenticationExit.INTERRUPTED.value}' HUP INT TERM
/usr/bin/timeout --foreground --kill-after=5s 120s /usr/bin/sudo -v
case $? in
    0) ;;
    124|137) exit {GuidedAuthenticationExit.TIMED_OUT.value} ;;
    129|130|143) exit {GuidedAuthenticationExit.INTERRUPTED.value} ;;
    *) exit {GuidedAuthenticationExit.FAILED.value} ;;
esac
/usr/bin/stty echo || exit 1
trap - HUP INT TERM
"""

# Refresh only an already authorized timestamp and stop with the deployment.
_RECORDED_SUDO_REFRESH = """(
    timer_pid=
    trap 'if [ -n "$timer_pid" ]; then kill "$timer_pid" 2>/dev/null; wait "$timer_pid" 2>/dev/null; fi; exit 0' HUP INT TERM
    while :; do
        /usr/bin/sleep 30 &
        timer_pid=$!
        wait "$timer_pid" || exit 0
        timer_pid=
        /usr/bin/sudo -n -v >/dev/null 2>&1 || exit 0
    done
) </dev/null &
refresh_pid=$!
trap 'kill "$refresh_pid" 2>/dev/null; wait "$refresh_pid" 2>/dev/null' EXIT
"""


def _run_guided_recording(
    command: str, log_file: Path, cwd: Path, env: Mapping[str, str], timeout_seconds: float,
) -> BoundedProcessResult | GuidedAuthenticationExit:
    print("The installer is opening its recorded terminal. Wait for its sudo prompt before "
          "entering a password. Authentication has a two-minute limit. Press Ctrl+C to cancel.",
          flush=True)
    # The protected run directory is unique and retained as evidence. Keep
    # the claim in place so a late recorder cannot dispatch after a refusal.
    gate = log_file.with_suffix(".launch-claim")
    shell_command = (
        _RECORDED_AUTH + _RECORDED_SUDO_REFRESH
        + f"/usr/bin/mkdir -m 700 -- {shlex.quote(str(gate))} || exit 1\n" + command
    )
    try:
        result = _run_bounded_process(
            ["/usr/bin/env", "SHELL=/bin/sh", "script", "-q", "-e", "--echo", "never",
             "--log-out", str(log_file), "-c", shell_command],
            cwd=cwd, env=env, timeout_seconds=timeout_seconds, stdin=None,
        )
    except OSError:
        if _block_guided_launch(gate):
            return GuidedAuthenticationExit.RECORDER_FAILED
        raise
    if not _block_guided_launch(gate):
        return result
    if result.timed_out or result.returncode == GuidedAuthenticationExit.TIMED_OUT:
        return GuidedAuthenticationExit.TIMED_OUT
    if result.interrupted or result.returncode in {-2, -15, 130, 143, GuidedAuthenticationExit.INTERRUPTED}:
        return GuidedAuthenticationExit.INTERRUPTED
    if result.returncode == GuidedAuthenticationExit.FAILED:
        return GuidedAuthenticationExit.FAILED
    return GuidedAuthenticationExit.RECORDER_FAILED


def _block_guided_launch(gate: Path) -> bool:
    # Only the successful claimant may proceed. If the shell won, its exit
    # is a deployment outcome even when it matches a reserved auth status.
    try:
        gate.mkdir(mode=0o700)
    except FileExistsError:
        return False
    return True


def phase_timeout(env: Mapping[str, str]) -> float:
    try:
        timeout = float(env.get("TSW_INSTALL_PHASE_TIMEOUT_SECONDS", "3600"))
    except ValueError as exc:
        raise InstallerError("TSW_INSTALL_PHASE_TIMEOUT_SECONDS must be a number.") from exc
    if timeout <= 0:
        raise InstallerError("TSW_INSTALL_PHASE_TIMEOUT_SECONDS must be positive.")
    return timeout


def run_phase_process(
    command: str, log_file: Path, options: InstallerOptions,
    env: Mapping[str, str], cwd: Path, timeout_seconds: float,
) -> BoundedProcessResult | GuidedAuthenticationExit:
    if options.headless:
        with log_file.open("w", encoding="utf-8") as output:
            return _run_bounded_process(
                ["bash", "-lc", command], cwd=cwd, env=env, timeout_seconds=timeout_seconds, stdout=output,
            )
    if options.expected_guided_plan is not None:
        return _run_guided_recording(command, log_file, cwd, env, timeout_seconds)
    return _run_bounded_process(
        ["script", "-q", "-e", "-c", command, log_file.as_posix()],
        cwd=cwd, env=env, timeout_seconds=timeout_seconds, stdin=None,
    )
