"""Local engineering target checks. No discovery, enrollment or remote execution."""

import hashlib
import os
import stat
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol


class Target(StrEnum):
    LINUX = "native-linux"
    WINDOWS = "native-windows"
    GUEST = "wsl2"


class Denied(Exception):
    """Only fixed reason codes may cross the local verification boundary."""


@dataclass(frozen=True, repr=False)
class Binding:
    identity: str
    parent: str = ""
    distribution: str = ""


@dataclass(frozen=True, repr=False)
class Observation:
    platform: Target
    binding: Binding
    capabilities: frozenset[str]
    pinned: bool = False
    local: bool = False
    linux_enrollment_verified: bool = False


class Enrollment(Protocol):
    def approved(self, target: Target) -> Binding | None: ...

    def observe(self, target: Target) -> Observation: ...


@dataclass(frozen=True)
class Context:
    target: Target
    parent: Target | None = None


_REQUIRED = {
    Target.LINUX: frozenset({"python3", "git"}),
    Target.WINDOWS: frozenset({"powershell", "git"}),
    Target.GUEST: frozenset({"linux-shell", "git"}),
}


def linux_enrolled(record: Path, machine_id: Path) -> bool:
    """Compare on the Linux destination. Never create or update enrollment."""
    try:
        fd = os.open(record, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600):
                return False
            expected = stream.read(66)
        identity = machine_id.read_bytes()
        digest = hashlib.sha256(identity).hexdigest().encode("ascii")
        return bool(identity.strip()) and expected in (digest, digest + b"\n")
    except (OSError, ValueError):
        return False


class _Mismatch(Exception):
    """Fixed internal reason independent of provider diagnostics."""


def _verify(port: Enrollment, target: Target, extra: frozenset[str],
            parent: Binding | None = None) -> Binding:
    approved = port.approved(target)
    if not approved or not approved.identity.strip():
        raise _Mismatch("ENROLLMENT_MISSING")
    if target is Target.GUEST:
        if parent is None or approved.parent != parent.identity or approved.identity == parent.identity:
            raise _Mismatch("PARENT_MISMATCH")
        if not approved.parent.strip() or not approved.distribution.strip():
            raise _Mismatch("GUEST_BINDING_MISSING")
    elif approved.parent or approved.distribution:
        raise _Mismatch("INVALID_HOST_BINDING")
    actual = port.observe(target)
    if actual.platform is not target:
        raise _Mismatch("PLATFORM_MISMATCH")
    if target is Target.LINUX and actual.linux_enrollment_verified is not True:
        raise _Mismatch("LINUX_ENROLLMENT_MISSING")
    if actual.binding != approved:
        raise _Mismatch("IDENTITY_MISMATCH")
    if actual.local is not True and actual.pinned is not True:
        raise _Mismatch("TRUST_MISSING")
    if not (_REQUIRED[target] | extra) <= actual.capabilities:
        raise _Mismatch("CAPABILITY_MISSING")
    return approved


def resolve(port: Enrollment, target: Target, extra: frozenset[str] = frozenset()) -> Context:
    """Check the parent before probing a named guest. Return logical references only."""
    if not isinstance(target, Target):
        raise Denied("INVALID_TARGET")
    try:
        if target is Target.GUEST:
            host = _verify(port, Target.WINDOWS, frozenset({"wsl2"}))
            _verify(port, target, extra, host)
            return Context(target, Target.WINDOWS)
        _verify(port, target, extra)
        return Context(target)
    except _Mismatch as error:
        reason = str(error)
    except Exception:
        reason = "OBSERVATION_UNAVAILABLE"
    raise Denied(reason)
