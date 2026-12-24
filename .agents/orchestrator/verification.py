"""Decide D8 readiness from an approved plan and independently checked evidence."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Mapping


class Stage(StrEnum):
    PRE_COMMIT = "pre_commit"
    CHECKPOINT = "checkpoint"
    CANDIDATE = "candidate"
    MERGE = "merge"


class Kind(StrEnum):
    LOCAL = "LOCAL"
    LIVE = "LIVE"
    EXTERNAL = "EXTERNAL_GATE"


@dataclass(frozen=True)
class Requirement:
    name: str
    due: Stage
    kind: Kind
    mandatory_report: bool = False


@dataclass(frozen=True)
class Result:
    state: str
    evidence: str = ""


def preflight(check: Requirement, authorized: frozenset[str]) -> str | None:
    """Call before dispatch with the scoped authorization set for this run."""
    if check.name in authorized:
        return None
    if check.kind == Kind.LIVE:
        return "LIVE_CONSENT_MISSING"
    return f"{check.kind}_AUTHORIZATION_MISSING"


def blockers(
    stage: Stage,
    plan: tuple[Requirement, ...],
    authorized: frozenset[str],
    results: Mapping[str, Result],
) -> dict[str, str]:
    """Return all reasons to withhold this transition. Never run a check."""
    stages = list(Stage)
    cutoff = stages.index(stage)
    if len({item.name for item in plan}) != len(plan):
        raise ValueError("duplicate check name")
    blocked = {}
    required = 0
    for item in plan:
        if not item.name.strip() or not isinstance(item.kind, Kind):
            raise ValueError("invalid check")
        advisory = item.name == "Q11" and not item.mandatory_report
        if stages.index(item.due) > cutoff or advisory:
            continue
        required += 1
        reason = preflight(item, authorized)
        result = results.get(item.name)
        if reason:
            blocked[item.name] = reason
        elif result is None:
            blocked[item.name] = f"{item.kind}_EVIDENCE_MISSING"
        elif result.state != f"{item.kind}_VERIFIED":
            blocked[item.name] = (
                result.state if result.state.startswith(f"{item.kind}_")
                else f"{item.kind}_INVALID_STATE"
            )
        elif not result.evidence.strip():
            blocked[item.name] = f"{item.kind}_EVIDENCE_MISSING"
    return blocked if required else {"D8": "NO_REQUIRED_CHECKS"}
