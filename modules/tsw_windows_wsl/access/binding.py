"""Stage only the reviewed external binding in the ignored guest state."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

from . import private_directory, require

PAYLOAD = Path(__file__).resolve().parents[1] / "bridge"
BASE = "modules/tsw_windows_wsl/bootstrap/"
CONFIG = BASE + "tws-wsl-bridge.config.json"
MEMBERS = {
    "host-bindings.json": "5319e9bafe8dc87986cd15d7a01ffe31b454662daf0f6ea8c6dde277e504ab18",
    BASE + "tws-wsl-bridge.ps1": "48c87ab89fbc7d9d10e4224dd7518b7d71b44fd4943cd2210e8bf78ad576ba96",
    BASE + "tws-wsl-bridge-service.ps1": "cbb30b1039399a89ca8527d497b6e84bf84f7295b8be2a9b8046b7ffd038a1e5",
}


def config(distro):
    return dict(distro=distro, listenAddress="127.0.0.1", hostsAddress="127.0.0.1",
                firewallRulePrefix="Tiny Swarm World", discoveryIntervalMinutes=1, hostNames=[])


def verify(directory, distro):
    private_directory(directory)
    expected = {*MEMBERS, CONFIG}
    for path in directory.rglob("*"):
        require(not path.is_symlink(), "Linked binding member")
        if path.is_dir():
            private_directory(path)
        else:
            require(path.relative_to(directory).as_posix() in expected, "Unexpected binding member")
    for name in expected:
        path = directory / name
        require(path.resolve() == path and path.is_file(), f"Missing or linked binding member: {name}")
        info = path.stat()
        require(info.st_uid == os.getuid() and info.st_nlink == 1 and not info.st_mode & 0o022,
                f"Unsafe binding ownership: {name}")
        if name == CONFIG:
            require(json.loads(path.read_text(encoding="utf-8-sig")) == config(distro), "Bridge target changed")
        else:
            require(hashlib.sha256(path.read_bytes()).hexdigest() == MEMBERS[name], f"Binding drift: {name}")


def prepare(root, distro, apply):
    require(distro and distro.lower() != "auto" and len(distro) <= 64, "Explicit guest name required")
    parent = root / ".tiny-swarm-world"
    target = parent / "wsl-host-binding"
    if os.path.lexists(parent):
        private_directory(parent)
    if os.path.lexists(target):
        verify(target, distro)
        return "Existing binding verified"
    contents = {}
    for name, digest in MEMBERS.items():
        path = PAYLOAD / name
        require(path.resolve() == path and path.is_file(), f"Missing or linked bridge asset: {name}")
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f"Unreviewed binding member: {name}")
        contents[name] = data
    if not apply:
        return f"Plan: stage verified loopback binding for {distro} under {target.name}"
    parent.mkdir(exist_ok=True, mode=0o700)
    private_directory(parent)
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        directory = Path(tmp)
        contents[CONFIG] = (json.dumps(config(distro), indent=2) + "\n").encode()
        for name, data in contents.items():
            path = directory / name
            for ancestor in reversed(path.relative_to(directory).parents):
                (directory / ancestor).mkdir(exist_ok=True, mode=0o700)
            path.write_bytes(data)
            path.chmod(0o600)
        verify(directory, distro)
        require(not os.path.lexists(target), "Binding appeared during staging")
        directory.rename(target)
    return "Loopback binding staged. Run the separate host preparation preview"
