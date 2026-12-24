"""Bounded engineering runs coordinated on one POSIX control host."""

import asyncio
import fcntl
import json
import os
import re
import tempfile
import uuid
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from targets import Denied, Target


@dataclass(frozen=True)
class Job:
    run_id: str
    candidate: str
    target: Target


@dataclass(frozen=True)
class Checkout:
    revision: str
    isolated: bool
    clean: bool


@dataclass(frozen=True)
class Lane:
    target: Target
    inspect: Callable[[Job], Awaitable[Checkout]]
    execute: Callable[[Job], Awaitable[bool]]
    timeout: float = 1200


def _write(path: Path, payload: dict) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
        stream.write(json.dumps(payload, sort_keys=True).encode())
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


@contextmanager
def _lock(store: Path, target: Target):
    resource = "linux" if target is Target.LINUX else "windows"
    with (store / f"{resource}.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield store / f"{resource}.pending"


def reconcile(store: Path, job: Job, inspect: Callable[[Job], bool]) -> bool:
    """Release a hold only after confirming the prior effect on the destination."""
    with _lock(store, job.target) as pending:
        if not pending.exists() or json.loads(pending.read_bytes()) != asdict(job):
            return False
        if inspect(job) is not True:
            return False
        _write(store / job.run_id / f"{job.target}.reconciled", asdict(job))
        pending.unlink()
        return True


async def _dispatch(store: Path, job: Job, lane: Lane) -> str:
    path = store / job.run_id / f"{job.target}.json"

    def record(state: str) -> str:
        _write(path, {**asdict(job), "state": state})
        return state

    try:
        with _lock(store, job.target) as pending:
            if pending.exists():
                return record("RECONCILE_REQUIRED")
            _write(pending, asdict(job))
            record("INSPECTING")
            try:
                async with asyncio.timeout(lane.timeout) as budget:
                    checkout = await lane.inspect(job)
                    if budget.expired():
                        return record("RECONCILE_REQUIRED")
                    if (checkout.revision != job.candidate or checkout.isolated is not True
                            or checkout.clean is not True):
                        state = "CHECKOUT_REJECTED"
                    else:
                        record("DISPATCHED")
                        result = await lane.execute(job)
                        if budget.expired() or type(result) is not bool:
                            return record("RECONCILE_REQUIRED")
                        state = "PASSED" if result else "FAILED"
            except asyncio.CancelledError:
                record("RECONCILE_REQUIRED")
                raise
            except Exception:
                return record("RECONCILE_REQUIRED")
            record(state)
            pending.unlink()
            return state
    except BlockingIOError:
        return record("BUSY")


async def dispatch(store: Path, candidate: str, lanes: tuple[Lane, ...]) -> dict[Target, Job]:
    """Run Linux independently of the ordered Windows and WSL2 sequence."""
    if not re.fullmatch("[0-9a-f]{40}", candidate) or not lanes:
        raise Denied("INVALID_PLAN")
    selected = {}
    for lane in lanes:
        if (not isinstance(lane.target, Target) or lane.target in selected
                or not 0 < lane.timeout <= 3600):
            raise Denied("INVALID_LANE")
        selected[lane.target] = lane
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex
    directory = store / run_id
    directory.mkdir(mode=0o700)
    jobs = {target: Job(run_id, candidate, target) for target in Target if target in selected}
    _write(directory / "plan.json", {key: asdict(value) for key, value in jobs.items()})

    async def sequence(*targets: Target) -> None:
        for target in targets:
            if target in jobs:
                await _dispatch(store, jobs[target], selected[target])

    async with asyncio.TaskGroup() as group:
        group.create_task(sequence(Target.LINUX))
        group.create_task(sequence(Target.WINDOWS, Target.GUEST))
    return jobs
