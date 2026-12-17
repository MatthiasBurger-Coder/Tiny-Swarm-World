"""Messages and exit codes exchanged between guided setup and the installer."""

from __future__ import annotations

import os
import re
from enum import IntEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tiny_swarm_world.infrastructure.adapters.guided_setup import GuidedSetup


INSTALL = "./install.sh"
PLAN_PREFIX = "Guided plan fingerprint: "
GUIDED_COMMITTED_PREFIX = "Guided committed installation: "
GUIDED_PLAN_REFUSED = 65
PLAN_ENV = "TSW_GUIDED_PLAN_NONCE"
EXPECTED_ENV = "TSW_GUIDED_PLAN_EXPECTED"


class GuidedAuthenticationExit(IntEnum):
    """The recorder stopped before dispatching the guided deployment."""

    FAILED = 66
    TIMED_OUT = 67
    INTERRUPTED = 68
    RECORDER_FAILED = 69

    @property
    def reason(self) -> str:
        return {
            self.FAILED: "sudo authentication failed in the recorded terminal. Review the sudo message.",
            self.TIMED_OUT: "Recorded terminal sudo authentication timed out.",
            self.INTERRUPTED: "Recorded terminal sudo authentication was interrupted.",
            self.RECORDER_FAILED: "The recorded terminal stopped before it could launch deployment.",
        }[self]


def preview(setup: GuidedSetup, nonce: str, recovery_args: tuple[str, ...]) -> str | None:
    code, output = setup.run(
        "plan", INSTALL, "--dry-run", *setup.profile_args, "--guided-plan", *recovery_args,
        capture=True, read_only=True, env={**os.environ, PLAN_ENV: nonce, EXPECTED_ENV: ""},
    )
    lines = output.splitlines()
    for line in lines:
        if not line.startswith((PLAN_PREFIX, GUIDED_COMMITTED_PREFIX)):
            print(line)
    if code:
        setup.child_exit(code, mutating=False)
    stamps = [line.removeprefix(PLAN_PREFIX) for line in lines if line.startswith(PLAN_PREFIX)]
    committed = [line.removeprefix(GUIDED_COMMITTED_PREFIX) for line in lines if line.startswith(GUIDED_COMMITTED_PREFIX)]
    if committed:
        if recovery_args and not stamps and len(committed) == 1 and re.fullmatch(r"[0-9a-f]{64}", committed[0]):
            return None
        setup.stop("BLOCKED", "Invalid committed installation observation.", 2)
    if len(stamps) != 1 or not re.fullmatch(r"[0-9a-f]{64}", stamps[0]):
        setup.stop("BLOCKED", "Installation observation is unavailable.", 2)
    return stamps[0]
