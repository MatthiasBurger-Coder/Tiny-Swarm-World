"""Evaluate the reviewed matrix against sanitized observations for one run."""

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Mapping

from targets import Target
from trace_matrix import Check, Plan


@dataclass(frozen=True)
class Observation:
    row_id: str
    criterion: str
    revision: str
    run_id: str
    candidate: str
    target: Target
    command: str
    source: str
    status: str
    skips: int
    observed: datetime
    artifact: str
    digest: str


@dataclass(frozen=True)
class Verdict:
    criterion: str
    links: tuple[tuple[str, str], ...]
    gaps: tuple[str, ...]

    @property
    def qualified(self) -> bool:
        return bool(self.links) and not self.gaps


@dataclass(frozen=True)
class Run:
    run_id: str
    candidate: str
    started: datetime
    evaluated: datetime


def _gap(run: Run, check: Check, item: Observation, reviewed: Mapping[str, str]) -> str | None:
    if item.run_id != run.run_id or item.candidate != run.candidate:
        return "STALE_RUN"
    if (item.criterion, item.revision) != (check.criterion, check.revision):
        return "CRITERION_MISMATCH"
    if item.target is not check.target or item.command != check.command:
        return "SCOPE_MISMATCH"
    if item.source != check.source or item.source not in ("LOCAL", "LIVE", "CI", "PR"):
        return "SOURCE_MISMATCH"
    if item.observed.utcoffset() is None or not run.started <= item.observed <= run.evaluated:
        return "INVALID_TIME"
    if item.status != "PASSED":
        return "NOT_PASSED"
    if type(item.skips) is not int or item.skips != 0:
        return "SKIPPED_OR_UNKNOWN"
    if (item.artifact != check.evidence_ref
            or not re.fullmatch(r"(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+[.](?:json|md|txt)", item.artifact)
            or not re.fullmatch("[a-f0-9]{64}", item.digest)
            or reviewed.get(item.artifact) != item.digest):
        return "ARTIFACT_UNVERIFIED"
    return None


def aggregate(plan: Plan, run: Run, observations: tuple[Observation, ...],
              reviewed: Mapping[str, str]) -> tuple[Verdict, ...]:
    """The trusted artifact catalogue must come from independent review of this run."""
    gaps = plan.uncovered()
    if gaps:
        raise ValueError("uncovered: " + ", ".join(gaps))
    if (not re.fullmatch("[a-f0-9]{32}", run.run_id)
            or not re.fullmatch("[a-f0-9]{40}", run.candidate)
            or run.candidate != plan.candidate or run.started.utcoffset() is None
            or run.evaluated.utcoffset() is None or run.evaluated < run.started):
        raise ValueError("invalid run scope")
    rows = {row.row_id: row for row in plan.checks}
    grouped = defaultdict(list)
    for item in observations:
        if item.row_id not in rows:
            raise ValueError("unplanned observation")
        grouped[item.row_id].append(item)
    links = defaultdict(list)
    problems = defaultdict(list)
    for key, check in sorted(rows.items()):
        entries = grouped[key]
        if len(entries) != 1:
            gap = "CONFLICT" if entries else "MISSING"
        else:
            gap = _gap(run, check, entries[0], reviewed)
        if gap:
            problems[check.criterion].append(f"{key}/{check.target}: {gap}")
        else:
            links[check.criterion].append((key, check.evidence_ref))
    return tuple(Verdict(key, tuple(links[key]), tuple(problems[key]))
                 for key in sorted({item.key for item in plan.criteria}))
