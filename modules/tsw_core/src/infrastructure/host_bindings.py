"""Private deployment binding supplied by the WSL edition."""
from __future__ import annotations

import json
import os
from pathlib import Path


def windows_bridge_binding(root: Path) -> Path:
    manifest = root / ".tiny-swarm-world/wsl-host-binding/host-bindings.json"
    distro = os.environ.get("WSL_DISTRO_NAME")
    if (not distro or Path(os.environ.get("TSW_HOST_BINDINGS_PATH", str(manifest))) != manifest
            or manifest.resolve() != manifest):
        raise RuntimeError("Unexpected WSL host binding location or distribution.")
    try:
        values = json.loads(manifest.read_text(encoding="utf-8"))
    except ValueError as error:
        raise RuntimeError("Malformed WSL binding.") from error
    if (values != {"version": 1, "transport": "stdio", "distro": distro}
            or type(values["version"]) is not int):
        raise RuntimeError("WSL binding does not match the stdio transport and distribution.")
    return manifest
