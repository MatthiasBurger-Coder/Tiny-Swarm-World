"""Stage only the reviewed external binding in the ignored guest state."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from .authority import require, private_directory

REVISION = "f57d30553475b1ab415429359e0e712ea7a0950a"
BASE = "modules/tsw_windows_wsl/bootstrap/"
CONFIG = BASE + "tws-wsl-bridge.config.json"
MEMBERS = {
    "host-bindings.json": "5319e9bafe8dc87986cd15d7a01ffe31b454662daf0f6ea8c6dde277e504ab18",
    BASE + "tws-wsl-bridge.ps1": "6f0c2a7a5ce2bcefda7eebc99a9849cefcdd518aef7362cf6df3d72d4acf8f49",
    BASE + "tws-wsl-bridge-service.ps1": "cbb30b1039399a89ca8527d497b6e84bf84f7295b8be2a9b8046b7ffd038a1e5",
    CONFIG: "ecb834709fe580452fbf2652663ceceb80f14d64229311ae4b3a69460fec9f92",
}


def config(distro):
    return dict(distro=distro, listenAddress="127.0.0.1", hostsAddress="127.0.0.1",
                firewallRulePrefix="Tiny Swarm World", discoveryIntervalMinutes=1, hostNames=[])


def verify(directory, distro):
    require(directory.resolve() == directory and directory.is_dir(), "Unsafe binding directory")
    for name, digest in MEMBERS.items():
        path = directory / name
        require(path.resolve() == path and path.is_file(), f"Missing or linked binding member: {name}")
        if name == CONFIG:
            require(json.loads(path.read_text(encoding="utf-8-sig")) == config(distro), "Bridge target changed")
        else:
            require(hashlib.sha256(path.read_bytes()).hexdigest() == digest, f"Binding drift: {name}")


def prepare(root, distro, apply):
    parent = root / ".tiny-swarm-world"
    target = parent / "wsl-host-binding"
    if os.path.lexists(target):
        verify(target, distro)
        return "Existing binding verified"
    contents = {}
    for name, digest in MEMBERS.items():
        data = subprocess.check_output(["git", "--no-optional-locks", "cat-file", "blob",
                                        REVISION + ":" + name], cwd=root, timeout=15)
        require(hashlib.sha256(data).hexdigest() == digest, f"Unreviewed binding member: {name}")
        contents[name] = data
    if not apply:
        return "Reviewed archive available. Plan: stage four guest binding files"
    parent.mkdir(exist_ok=True, mode=0o700)
    private_directory(parent)
    with tempfile.TemporaryDirectory(dir=parent) as tmp:
        directory = Path(tmp)
        contents[CONFIG] = (json.dumps(config(distro), indent=2) + "\n").encode()
        for name, data in contents.items():
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        verify(directory, distro)
        require(not os.path.lexists(target), "Binding appeared during staging")
        directory.rename(target)
    return "Loopback binding staged. Run the separate host preparation preview"
