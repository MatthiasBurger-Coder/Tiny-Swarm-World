"""Privileged portion of the WSL test fixture. No shell or caller-selected destination."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

if __package__:
    from . import https, nodes
    from .authority import require
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from access import https, nodes
    from access.authority import require

SOURCE = Path(__file__).resolve().parent
PREFIX = "tsw566-n26-"
RELAY = PREFIX + "https.service"
START = PREFIX + "nodes.service"


def files(pins):
    content = {nodes.PINS: (json.dumps(pins, sort_keys=True, indent=2) + "\n").encode()}
    for name in ("https", "nodes"):
        for suffix, folder in ((".py", "/usr/local/lib"), (".service", "/etc/systemd/system")):
            content[Path(folder) / (PREFIX + name + suffix)] = (SOURCE / (name + suffix)).read_bytes()
    return content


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


def check_units():
    for unit in (START, RELAY):
        require(systemctl("show", "-p", "FragmentPath", "--value", unit)
                == f"/etc/systemd/system/{unit}" and not systemctl("show", "-p", "DropInPaths", "--value", unit),
                "Unexpected systemd unit or override")


def relay_owned():
    return (https.HANDLE.is_file() and https.table_handle() == https.HANDLE.read_text()
            and systemctl("is-active", START, check=False) == "active"
            and systemctl("is-active", RELAY, check=False) == "active")


def install(pins, apply):
    require(os.geteuid() == 0, "Administrator privileges required")
    require(https.read("/usr/bin/systemd-detect-virt").strip() == "wsl"
            and "wsl2" in Path("/proc/sys/kernel/osrelease").read_text().lower(), "WSL2 only")
    rows = nodes.inventory()
    require(nodes.identities(rows) == pins and all(row["status"] == "Running" for row in rows),
            "Node identities or state changed")
    nodes.check_listener(nodes.listeners())
    content = files(pins)
    existing = compare(content)
    if existing:
        check_units()
        if systemctl("is-active", RELAY, check=False) == "active":
            require(relay_owned(), "Relay ownership mismatch")
            if systemctl("is-enabled", RELAY, check=False) != "enabled":
                require(apply, "Relay is disabled")
                systemctl("enable", RELAY)
            print("Owned relay already active")
            return
    else:
        for unit in (START, RELAY):
            require(systemctl("show", "-p", "LoadState", "--value", unit, check=False) == "not-found",
                    "Existing service conflicts with this installation")
    require(not https.table_handle() and not https.HANDLE.exists(), "Foreign or stale relay state")
    require(not https.read("/usr/bin/ss", "-ltnH", f"sport = :{https.PORT}"), "Relay port occupied")
    subprocess.run(["/usr/sbin/nft", "--check", "-f", "-"], input=https.rules(*https.addresses()),
                   text=True, timeout=10, check=True)
    if not apply:
        print("Plan: " + ("start verified units" if existing else "install ownership pins and two systemd units"))
        return
    if not existing:
        for path, data in content.items():
            with path.open("xb") as stream:
                stream.write(data)
                os.fchmod(stream.fileno(), 0o644 if path.suffix == ".service" else 0o600)
        systemctl("daemon-reload")
        compare(content)
        check_units()
    systemctl("enable", "--now", RELAY)
    for _ in range(20):
        if relay_owned():
            print("Relay enabled. Verify Windows HTTPS independently.")
            return
        time.sleep(0.5)
    raise RuntimeError("Relay did not become ready. Inspect the units before retrying.")


if __name__ == "__main__":
    try:
        require(sys.argv[1:] in (["check"], ["apply"]), "Invalid mode")
        install(json.load(sys.stdin), sys.argv[1] == "apply")
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(str(error) if type(error) in (ValueError, RuntimeError) else
                 "System check failed. Inspect the two units and any partial state before retrying.")
