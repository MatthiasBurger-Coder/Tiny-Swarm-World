"""Install the reviewed bridge runtime in the dedicated operator home only."""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
from urllib.request import urlopen

from . import workspace

# https://nodejs.org/dist/v22.22.1/SHASUMS256.txt
ARCHIVE = "node-v22.22.1-linux-x64"
URL = f"https://nodejs.org/dist/v22.22.1/{ARCHIVE}.tar.xz"
DIGEST = "9a6bc82f9b491279147219f6a18add1e18424dce90d41d2a5fcd69d4924ba3aa"


def ensure_node() -> None:
    home = workspace.operator_home()
    target = home / ".local/bin/node"
    if os.path.lexists(target) or Path("/usr/bin/node").is_file():
        return
    if input(f"Download {URL} and install only {target}? Type yes: ") != "yes":
        raise SystemExit(130)
    for folder in (target.parent.parent, target.parent):
        folder.mkdir(mode=0o700, exist_ok=True)
        workspace.directory(folder)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        archive = Path(temp) / "node.tar.xz"
        with urlopen(URL, timeout=60) as response:
            workspace.require(response.geturl() == URL, "Unexpected Node.js source")
            data = response.read(64 * 1024 * 1024)
        workspace.require(sha256(data).hexdigest() == DIGEST, "Node.js digest mismatch")
        archive.write_bytes(data)
        binary = Path(temp) / "node"
        with tarfile.open(archive, "r:xz") as bundle:
            member = bundle.getmember(f"{ARCHIVE}/bin/node")
            workspace.require(member.isfile(), "Missing Node.js binary")
            with bundle.extractfile(member) as source, binary.open("xb") as output:
                shutil.copyfileobj(source, output)
        binary.chmod(0o700)
        os.link(binary, target)
