"""Start only the pinned local Incus test topology on WSL boot."""
import json
from pathlib import Path
import subprocess
import time

PINS = Path("/etc/tsw566-n26-nodes.json")
NAMES = {"swarm-manager", "swarm-worker-1", "swarm-worker-2"}
KEYS = {"volatile.uuid", "user.tiny_swarm_world.installation_id", "user.tiny_swarm_world.operation_id"}


def inventory():
    rows = json.loads(subprocess.check_output(
        ["/usr/bin/incus", "list", "local:", "--project", "default", "--format", "json"], timeout=20))
    if len(rows) != len(NAMES) or {row["name"] for row in rows} != NAMES:
        raise RuntimeError("Expected the dedicated three-node installation")
    if any(row["status"] not in ("Stopped", "Running") for row in rows):
        raise RuntimeError("Unexpected node state")
    return rows


def identities(rows):
    return {row["name"]: {key: row["config"][key] for key in KEYS} for row in rows}


def listeners():
    return subprocess.check_output(
        ["/usr/bin/ss", "-ltnpH", "sport = :443"], text=True, timeout=5).splitlines()


def check_listener(lines):
    if len(lines) != 1 or lines[0].split()[3] != "127.0.0.1:443" or '"incusd"' not in lines[0]:
        raise RuntimeError("Require one Incus loopback listener on TCP 443")


def main():
    pins = json.loads(PINS.read_text())
    if set(pins) != NAMES or any(set(tags) != KEYS or not all(tags.values()) for tags in pins.values()):
        raise RuntimeError("Invalid node ownership pins")
    for name in sorted(pins):
        rows = inventory()
        if identities(rows) != pins:
            raise RuntimeError("Incus installation identity changed")
        if next(row["status"] for row in rows if row["name"] == name) == "Stopped":
            if name == "swarm-manager" and listeners():
                raise RuntimeError("Port 443 already in use")
            subprocess.run(["/usr/bin/incus", "start", "local:" + name, "--project", "default"],
                           check=True, timeout=90)
    for _ in range(40):
        lines = listeners()
        if lines:
            check_listener(lines)
            rows = inventory()
            if identities(rows) != pins or any(row["status"] != "Running" for row in rows):
                raise RuntimeError("Topology changed during startup")
            return
        time.sleep(1)
    raise RuntimeError("No verified Incus HTTPS listener")


if __name__ == "__main__":
    main()
