"""Report pending automated preparation to the guided setup caller."""

import os
import shlex
from pathlib import Path


GUIDED_PREVIEW_ENV = "TSW_GUIDED_PREPARATION_PREVIEW"
PREPARATION_PENDING = 20


def guided_preview() -> bool:
    return os.environ.get(GUIDED_PREVIEW_ENV) == "1"


def report_pending(message: str) -> int:
    if guided_preview():
        print(f"PREPARATION_REQUIRED: {message}")
        return PREPARATION_PENDING
    print(f"BLOCKED: {message} Next: ./modules/tsw_native_linux/boostrap/prepare_linux.sh")
    return 2


def report_standalone_next(*args: str, checkout: Path | None = None) -> None:
    if guided_preview() or os.environ.get("TSW_WSL_PREPARATION") == "1":
        return
    command = shlex.join(args)
    if checkout is not None:
        command = f"cd -- {shlex.quote(str(checkout))} && {command}"
    print(f"Next: {command}")
