"""Privileged portion of the WSL test fixture. No shell or caller-selected destination."""
import json
import os
from pathlib import Path
import subprocess
import sys

if __package__:
    from . import nodes, require
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from access import nodes, require

SOURCE = Path(__file__).resolve().parent
PREFIX = "tsw566-n26-"
LEGACY_RELAY = PREFIX + "https.service"
START = PREFIX + "nodes.service"


def files(pins):
    return {nodes.PINS: (json.dumps(pins, sort_keys=True, indent=2) + "\n").encode(), **unit_files()}


def unit_files():
    return {
        Path("/usr/local/lib") / (PREFIX + "nodes.py"): (SOURCE / "nodes.py").read_bytes(),
        Path("/etc/systemd/system") / START: (SOURCE / "nodes.service").read_bytes(),
    }


def compare(content):
    found = []
    for path, data in content.items():
        require(path.resolve() == path and not path.is_symlink() and path.parent.stat().st_uid == 0
                and not path.parent.stat().st_mode & 0o022, "Unsafe system destination")
        if path.exists():
            require(path.is_file() and path.stat().st_uid == 0 and not path.stat().st_mode & 0o022
                    and path.read_bytes() == data, f"Existing file differs: {path.name}")
            found.append(path)
    require(not found or len(found) == len(content), "Partial installation. Inspect existing files")
    return bool(found)


def systemctl(*args, check=True):
    return subprocess.run(["/usr/bin/systemctl", *args], check=check, capture_output=True,
                          timeout=65, text=True).stdout.strip()


def check_transport():
    require(systemctl("show", "-p", "LoadState", "--value", LEGACY_RELAY, check=False) == "not-found",
            "Remove the previous HTTPS relay before using stdio")
    require(not subprocess.check_output(["/usr/bin/ss", "-ltnH", "sport = :54443"], timeout=5).strip(),
            "Unexpected legacy HTTPS listener")


def check_units():
    require(systemctl("show", "-p", "FragmentPath", "--value", START) == f"/etc/systemd/system/{START}"
            and not systemctl("show", "-p", "DropInPaths", "--value", START),
            "Unexpected systemd unit or override")


def install(pins, apply):
    require(os.geteuid() == 0, "Administrator privileges required")
    require(subprocess.check_output(["/usr/bin/systemd-detect-virt"], text=True, timeout=5).strip() == "wsl"
            and "wsl2" in Path("/proc/sys/kernel/osrelease").read_text().lower(), "WSL2 only")
    check_transport()
    rows = nodes.inventory()
    require(nodes.identities(rows) == pins and all(row["status"] == "Running" for row in rows),
            "Node identities or state changed")
    nodes.check_listener(nodes.listeners())
    content = files(pins)
    existing = compare(content)
    if existing:
        check_units()
        if (systemctl("is-active", START, check=False) == "active"
                and systemctl("is-enabled", START, check=False) == "enabled"):
            print("Owned node unit already active")
            return
    else:
        require(systemctl("show", "-p", "LoadState", "--value", START, check=False) == "not-found",
                "Existing service conflicts with this installation")
    if not apply:
        print("Plan: " + ("enable verified node unit" if existing else "install ownership pins and node unit"))
        return
    if not existing:
        for path, data in content.items():
            with path.open("xb") as stream:
                stream.write(data)
                os.fchmod(stream.fileno(), 0o644 if path.suffix == ".service" else 0o600)
        systemctl("daemon-reload")
        require(compare(content), "Node unit installation incomplete")
        check_units()
    systemctl("enable", "--now", START)
    require(systemctl("is-active", START) == "active" and systemctl("is-enabled", START) == "enabled",
            "Node startup unavailable")
    print("Node startup enabled. Verify Windows HTTPS independently.")


if __name__ == "__main__":
    try:
        require(sys.argv[1:] in (["check"], ["apply"]), "Invalid mode")
        install(json.load(sys.stdin), sys.argv[1] == "apply")
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(str(error) if type(error) in (ValueError, RuntimeError) else
                 "System check failed. Inspect the node unit and any partial state before retrying.")
