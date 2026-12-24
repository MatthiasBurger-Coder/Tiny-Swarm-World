"""Run one authorized quality gate on the enrolled Linux destination."""

import hashlib
import os
import platform
import re
import shutil
import signal
import subprocess
import threading
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from targets import Binding, Denied, Observation, Target, linux_enrolled, resolve

GATE = "modules/tsw_core/tools/linux/quality_gate.py"
ALLOWED = {"quality", "test", "arch-tests", "arch-lint", "lint", "typecheck",
           "complexity", "verification-policy"}


@dataclass(frozen=True)
class Report:
    candidate: str
    command: tuple[str, ...]
    exit_code: int
    tests: int | None
    skipped: int | None
    target: Target = Target.LINUX

    @property
    def passed(self) -> bool:
        if self.command[-1] in {"quality", "test", "arch-tests"}:
            return self.exit_code == 0 and self.tests is not None and self.tests > 0
        return self.exit_code == 0


class LocalLinux:
    record = Path.home() / ".config/tiny-swarm-world/test-host-id"
    machine = Path("/etc/machine-id")

    def approved(self, target: Target) -> Binding | None:
        if target is not Target.LINUX or not linux_enrolled(self.record, self.machine):
            return None
        return Binding(self.record.read_text(encoding="ascii").strip())

    def observe(self, target: Target) -> Observation:
        kernel = platform.release() + Path("/proc/version").read_text()
        if platform.system() != "Linux" or re.search("microsoft|wsl", kernel, re.I):
            raise Denied("NATIVE_LINUX_REQUIRED")
        identity = hashlib.sha256(self.machine.read_bytes()).hexdigest()
        tools = frozenset(name for name in ("python3", "git") if shutil.which(name))
        return Observation(Target.LINUX, Binding(identity), tools, local=True,
                           linux_enrollment_verified=linux_enrolled(self.record, self.machine))


def clean_checkout(root: Path, candidate: str) -> None:
    if not re.fullmatch("[0-9a-f]{40}", candidate):
        raise Denied("INVALID_CANDIDATE")

    def git(*args: str) -> bytes:
        try:
            return subprocess.check_output(
                ["git", "--no-replace-objects", *args], cwd=root,
                stderr=subprocess.DEVNULL, timeout=30,
            )
        except (OSError, subprocess.SubprocessError):
            raise Denied("CHECKOUT_UNAVAILABLE") from None

    if any(key in os.environ for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")):
        raise Denied("GIT_OVERRIDE")
    if git("rev-parse", "--show-toplevel").rstrip(b"\n") != os.fsencode(root.resolve()):
        raise Denied("ROOT_MISMATCH")
    if git("rev-parse", "HEAD").strip() != candidate.encode():
        raise Denied("CANDIDATE_MISMATCH")
    if git("status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"):
        raise Denied("DIRTY_CHECKOUT")


def _execute(root: Path, command: tuple[str, ...], timeout: float) -> tuple[int, bytes]:
    tail: deque[bytes] = deque(maxlen=16)
    with subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, start_new_session=True) as process:
        assert process.stdout is not None
        stream = process.stdout

        def drain() -> None:
            while chunk := stream.read(4096):
                tail.append(chunk)

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise Denied("TIMEOUT_RECONCILE") from None
        reader.join(timeout=5)
        if reader.is_alive():
            os.killpg(process.pid, signal.SIGKILL)
            raise Denied("OUTPUT_INCOMPLETE")
    return code, b"".join(tail)


def run(root: Path, candidate: str, gate: str, *, authorized: bool,
        timeout: int = 1200) -> Report:
    if authorized is not True:
        raise Denied("LOCAL_AUTHORIZATION_MISSING")
    if gate not in ALLOWED or not 0 < timeout <= 3600:
        raise Denied("INVALID_GATE_REQUEST")
    resolve(LocalLinux(), Target.LINUX)
    clean_checkout(root, candidate)
    command = ("python3", GATE, gate)
    code, output = _execute(root, command, timeout)
    clean_checkout(root, candidate)
    counts = re.findall(rb"^Ran (\d+) tests? in [^\n]+", output, re.M)
    tests = int(counts[-1]) if counts else None
    skips = re.findall(rb"skipped=(\d+)", output.rsplit(b"Ran ", 1)[-1])
    return Report(candidate, command, code, tests, int(skips[-1]) if skips else 0 if counts else None)
