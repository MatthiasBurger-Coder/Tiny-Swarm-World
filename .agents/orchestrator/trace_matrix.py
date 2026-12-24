"""Plan one observation per scoped scenario and target, independently of results."""

import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from targets import Target


@dataclass(frozen=True)
class Criterion:
    key: str
    revision: str
    scenario: str
    targets: frozenset[Target]


@dataclass(frozen=True)
class Check:
    row_id: str
    criterion: str
    revision: str
    scenario: str
    target: Target
    command: str
    expected: str
    evidence_ref: str
    owner: str
    source: str = "LOCAL"


@dataclass(frozen=True)
class Plan:
    candidate: str
    criteria: tuple[Criterion, ...]
    checks: tuple[Check, ...]

    def uncovered(self) -> tuple[str, ...]:
        if not self.candidate.strip() or not self.criteria:
            raise ValueError("candidate and mandatory criteria required")
        required = {}
        revisions = {}
        for criterion in self.criteria:
            key = (criterion.key, criterion.revision, criterion.scenario)
            if not all(part.strip() for part in key) or key in required or not criterion.targets:
                raise ValueError(f"invalid scope for {criterion.key}")
            if not all(isinstance(target, Target) for target in criterion.targets):
                raise ValueError(f"invalid target for {criterion.key}")
            if revisions.setdefault(criterion.key, criterion.revision) != criterion.revision:
                raise ValueError(f"conflicting revisions for {criterion.key}")
            required[key] = set(criterion.targets)

        remaining = {key: set(targets) for key, targets in required.items()}
        ids = set()
        for check in self.checks:
            key = (check.criterion, check.revision, check.scenario)
            if (not isinstance(check.target, Target)
                    or check.target not in required.get(key, ()) or check.row_id in ids):
                raise ValueError(f"invalid check for {check.criterion}")
            if not all(value.strip() for value in (check.row_id, check.command, check.expected,
                                                    check.evidence_ref, check.owner)):
                raise ValueError(f"incomplete check for {check.criterion}")
            ids.add(check.row_id)
            remaining[key].discard(check.target)
        return tuple(sorted(f"{key}@{revision}: {scenario} [{target}]"
                            for (key, revision, scenario), targets in remaining.items()
                            for target in targets))

    def handoff(self, directory: Path, worktree: Path) -> Path:
        """Publish the plan and all gaps atomically in the durable issue directory."""
        root = directory.resolve()
        if root.is_relative_to(worktree.resolve()) or not re.fullmatch(r"issue-[1-9][0-9]*", root.name):
            raise ValueError("expected an issue directory outside the disposable worktree")
        gaps = self.uncovered()
        payload = {
            "candidate": self.candidate,
            "criteria": [{**asdict(item), "targets": sorted(item.targets)} for item in self.criteria],
            "checks": [asdict(item) for item in self.checks],
            "uncovered": gaps,
        }
        data = json.dumps(payload, sort_keys=True, indent=2) + "\n"
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        dest = root / "trace_matrix.json"
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as stream:
            temp = Path(stream.name)
        try:
            temp.write_text(data, encoding="utf-8")
            os.replace(temp, dest)
        finally:
            temp.unlink(missing_ok=True)
        return dest
