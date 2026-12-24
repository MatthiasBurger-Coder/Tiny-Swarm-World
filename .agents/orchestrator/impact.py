"""Compute required verification contexts from reviewed criteria and changed paths."""

import re
from dataclasses import dataclass
from enum import StrEnum

from targets import Target


class Scope(StrEnum):
    NATIVE = "native"
    WSL = "wsl"
    SHARED = "shared"
    NETWORK = "network"
    SERVICE = "service"
    RELEASE = "release"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Criterion:
    name: str
    scope: Scope
    live: bool | None = None


@dataclass(frozen=True)
class Lane:
    target: Target
    checks: tuple[str, ...]
    reason: str
    live: str


@dataclass(frozen=True)
class Matrix:
    lanes: tuple[Lane, ...]
    review: tuple[str, ...]


_CHECKS = {
    Target.LINUX: ("native Python quality gate",),
    Target.WINDOWS: ("Pester 5 host contracts", "Windows setup preflight"),
    Target.GUEST: ("named guest registration and bridge", "guest regression suite"),
}


def scope_of(path: str) -> Scope:
    if "\\" in path or any(part in {"", ".", ".."} for part in path.split("/")):
        return Scope.UNKNOWN
    if path in {"install.sh", "setup_linux.sh", "tsw", "pyproject.toml", "setup.py"}:
        return Scope.SHARED
    if re.search(r"bootstrap|boostrap", path.lower()):
        return Scope.UNKNOWN
    if path == "setup_wsl.ps1" or path.startswith("modules/tsw_windows_wsl/"):
        return Scope.WSL
    if path.startswith("modules/tsw_core/"):
        return Scope.SHARED
    if path.startswith("modules/tsw_native_linux/"):
        if re.search(r"network|service|release|swarm|stack|upgrade|install", path.lower()):
            return Scope.SHARED
        if path.startswith(("modules/tsw_native_linux/tests/", "modules/tsw_native_linux/tools/")):
            return Scope.NATIVE
    return Scope.UNKNOWN


def classify(paths: tuple[str, ...], criteria: tuple[Criterion, ...]) -> Matrix:
    reasons = []
    review = []
    all_targets = False
    if not paths or not criteria:
        review.append("missing paths or criteria")
    for path in sorted(set(paths)):
        scope = scope_of(path)
        if scope is Scope.UNKNOWN:
            review.append(f"unclassified path: {path}")
        all_targets |= scope is not Scope.NATIVE
        reasons.append(f"{path} ({scope})")

    seen = set()
    live = set()
    for item in criteria:
        if not item.name.strip() or item.name in seen:
            review.append("invalid or duplicate criterion")
        seen.add(item.name)
        if not isinstance(item.scope, Scope) or item.scope is Scope.UNKNOWN:
            review.append(f"unclassified criterion: {item.name}")
        if type(item.live) is not bool:
            review.append(f"live applicability unresolved: {item.name}")
        elif item.live:
            if item.scope is Scope.NATIVE:
                live.add(Target.LINUX)
            elif item.scope is Scope.WSL:
                live.update((Target.WINDOWS, Target.GUEST))
            else:
                live.update(Target)
        all_targets |= item.scope is not Scope.NATIVE
        reasons.append(f"{item.name} ({item.scope})")

    lanes = []
    for target in Target:
        required = all_targets or bool(review) or target is Target.LINUX
        reason = ", ".join(reasons + review)
        if not required:
            reason = "Excluded after native-only classification of " + reason
        elif target is Target.LINUX:
            reason = "Native regression baseline for " + reason
        applicability = "LIVE_NOT_APPLICABLE"
        if target in live:
            applicability = "LIVE_REQUIRED"
        elif review:
            applicability = "REVIEW_REQUIRED"
        lanes.append(Lane(target, _CHECKS[target] if required else (), reason, applicability))
    return Matrix(tuple(lanes), tuple(review))
