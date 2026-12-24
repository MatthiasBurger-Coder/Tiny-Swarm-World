"""Reconcile reviewed Git delivery through a task-bound operator."""

import fcntl
import json
import re
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from coordinator import _write


class Mode(StrEnum):
    AUTHOR = "workflow-create"
    CHECKPOINT = "checkpoint"
    PUSH = "push"
    AUTO = "push-auto"


class Effect(StrEnum):
    MERGE = "merge"
    CLOSE = "close"
    REMOTE = "delete-remote"
    WORKTREE = "remove-worktree"
    LOCAL = "delete-local"


@dataclass(frozen=True)
class Task:
    repository: str
    issue: int
    pr: int
    branch: str
    head: str
    base: str


@dataclass(frozen=True)
class Snapshot:
    task: Task
    state: str
    reviews: bool
    ci: bool
    sonar: str
    accepted: bool
    merge: str | None = None
    integrated: bool = False
    closed: bool | None = None
    owned_clean: bool = False
    remote: bool | None = None
    worktree: bool | None = None
    local: bool | None = None


class Operator(Protocol):
    def observe(self) -> Snapshot: ...

    def apply(self, effect: Effect, expected: Task) -> None: ...


def _next(task: Task, snapshot: Snapshot, grants: frozenset[Effect]) -> Effect | str:
    if snapshot.task != task:
        return "STALE_BINDING"
    if (snapshot.accepted is not True or snapshot.reviews is not True or snapshot.ci is not True
            or snapshot.sonar not in ("VERIFIED", "NOT_APPLICABLE")):
        return "GATES_UNVERIFIED"
    if snapshot.state == "MERGEABLE" and not snapshot.merge:
        return Effect.MERGE if Effect.MERGE in grants else "MERGE_NOT_AUTHORIZED"
    if (snapshot.state != "MERGED" or snapshot.integrated is not True
            or not re.fullmatch("[0-9a-f]{40}", snapshot.merge or "")):
        return "MERGE_UNCONFIRMED"
    if type(snapshot.closed) is not bool:
        return "ISSUE_UNKNOWN"
    if Effect.CLOSE in grants and snapshot.closed is False:
        return Effect.CLOSE
    for action, present in ((Effect.REMOTE, snapshot.remote),
                            (Effect.WORKTREE, snapshot.worktree),
                            (Effect.LOCAL, snapshot.local)):
        if action not in grants:
            continue
        if type(present) is not bool:
            return "RESOURCE_UNKNOWN"
        if present is False:
            continue
        if snapshot.owned_clean is not True:
            return "PRESERVE_RESOURCES"
        if action is Effect.LOCAL and snapshot.worktree is not False:
            return "BRANCH_IN_USE"
        return action
    return "COMPLETE"


def reconcile(task: Task, mode: Mode, grants: frozenset[Effect], operator: Operator,
              directory: Path, worktree: Path) -> str:
    """Resume after publication. Re-read independent state before and after each effect."""
    if (not re.fullmatch("[a-f0-9]{40}", task.head) or not re.fullmatch("[a-f0-9]{40}", task.base)
            or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", task.repository)
            or task.issue <= 0 or task.pr <= 0 or not task.branch
            or task.branch.startswith(("-", "refs/")) or ".." in task.branch
            or task.branch in ("main", "master", "develop")):
        raise ValueError("invalid delivery binding")
    if directory.resolve().is_relative_to(worktree.resolve()):
        raise ValueError("checkpoint inside disposable worktree")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = directory / f"delivery-{task.issue}-{task.pr}.json"
    with file.with_suffix(".lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return _locked(task, mode, grants, operator, file, worktree.resolve())


def _locked(task: Task, mode: Mode, grants: frozenset[Effect], operator: Operator,
            file: Path, worktree: Path) -> str:
    prior = json.loads(file.read_bytes()) if file.exists() else {}
    if prior and prior["worktree"] != str(worktree):
        return "STALE_BINDING"
    if prior and prior["task"] != asdict(task):
        return "STALE_BINDING"

    def checkpoint(status: str, merge: str | None) -> str:
        _write(file, {"task": asdict(task), "status": status, "merge": merge,
                      "worktree": str(worktree), "grants": sorted(grants)})
        return status

    if mode is not Mode.AUTO:
        return checkpoint("PUBLICATION_ONLY", prior.get("merge"))
    previous = prior.get("merge")
    attempted = set()
    while True:
        try:
            snapshot = operator.observe()
        except Exception:
            return checkpoint("OBSERVATION_UNAVAILABLE", previous)
        if previous and snapshot.merge != previous:
            return checkpoint("MERGE_CHANGED", previous)
        effect = _next(task, snapshot, grants)
        if (snapshot.task == task and snapshot.state == "MERGED" and snapshot.integrated is True
                and re.fullmatch("[0-9a-f]{40}", snapshot.merge or "")):
            previous = snapshot.merge
        if not isinstance(effect, Effect):
            return checkpoint(effect, previous)
        if effect in attempted:
            return checkpoint("EFFECT_UNCONFIRMED", previous)
        attempted.add(effect)
        checkpoint(f"VERIFY_{effect.name}", previous)
        try:
            operator.apply(effect, task)
        except Exception:
            return checkpoint(f"VERIFY_{effect.name}", previous)
