"""Stage the single, guest-owned stdio transport declaration."""
import json
import os
from pathlib import Path
import re
import tempfile

from . import private_directory, require


def manifest(distro: str) -> bytes:
    require(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", distro)) and distro.lower() != "auto",
            "Explicit guest name required")
    return (json.dumps(dict(version=1, transport="stdio", distro=distro), indent=2) + "\n").encode()


def verify(directory: Path, distro: str) -> None:
    private_directory(directory.parent)
    private_directory(directory)
    path = directory / "host-bindings.json"
    require(list(directory.iterdir()) == [path], "Unexpected binding member")
    require(path.resolve() == path and path.is_file(), "Missing or linked binding manifest")
    info = path.stat()
    require(info.st_uid == os.getuid() and info.st_nlink == 1 and not info.st_mode & 0o077,
            "Unsafe binding ownership")
    expected = manifest(distro)
    require(info.st_size == len(expected) and path.read_bytes() == expected, "Bridge target changed")


def prepare(root: Path, distro: str, apply: bool) -> str:
    content = manifest(distro)
    parent = root / ".tiny-swarm-world"
    target = parent / "wsl-host-binding"
    if os.path.lexists(parent):
        private_directory(parent)
    if os.path.lexists(target):
        verify(target, distro)
        return "Existing binding verified"
    if not apply:
        return f"Plan: stage stdio binding for {distro} under {target.name}"
    parent.mkdir(exist_ok=True, mode=0o700)
    private_directory(parent)
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        directory = Path(tmp)
        path = directory / "host-bindings.json"
        path.write_bytes(content)
        path.chmod(0o600)
        verify(directory, distro)
        require(not os.path.lexists(target), "Binding appeared during staging")
        directory.rename(target)
    return "Stdio binding staged. Run the separate host preparation preview"
