"""Read-only Git preflight shared by engineering destinations."""

import os
import re
import subprocess
from pathlib import Path

from targets import Denied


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
    if Path(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\r\n"))) != root.resolve():
        raise Denied("ROOT_MISMATCH")
    if git("rev-parse", "HEAD").strip() != candidate.encode():
        raise Denied("CANDIDATE_MISMATCH")
    if git("status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"):
        raise Denied("DIRTY_CHECKOUT")
