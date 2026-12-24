"""Advisory snapshots only. No installation lease, elevated commands or repair."""
from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys


def output(*args: str) -> str:
    return subprocess.check_output(args, stderr=subprocess.DEVNULL, text=True, timeout=5).strip()


def node_state(checkpoint) -> str:
    # Query the already active local daemon without invoking an initializing CLI.
    endpoint = next((path for path in ("/run/incus/unix.socket", "/var/lib/incus/unix.socket")
                     if Path(path).is_socket()), None)
    if not endpoint:
        return "unavailable"
    raw = output("/usr/bin/curl", "-q", "--fail", "--silent", "--noproxy", "*",
                 "--unix-socket", endpoint, "http://localhost/1.0/instances?recursion=1")
    rows = {row["name"]: row for row in json.loads(raw)["metadata"]}
    expected = {**checkpoint.worker_uuids, checkpoint.intent.node_name: checkpoint.instance_uuid}
    for name, uuid in expected.items():
        row = rows[name]
        if not uuid or row["config"]["volatile.uuid"] != str(uuid):
            return "identity"
        if row["status"] != "Running":
            return "startup"
    return "running"


def linux_state(revision: str, active: bool) -> tuple[str, str]:
    from .recovery import inspect_creation

    try:
        # A concurrent handoff can invalidate this observation. Never authorize from it.
        state, checkpoint = inspect_creation(Path.cwd(), revision)
    except Exception:
        return "blocked", "unchecked"
    if state != "committed" or not active:
        return state, "unchecked"
    try:
        return state, node_state(checkpoint)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        return state, "unavailable"


def address() -> str:
    try:
        links = json.loads(output("/usr/sbin/ip", "-j", "-4", "addr", "show", "eth0"))
        ip, = [item["local"] for link in links for item in link["addr_info"] if item["family"] == "inet"]
        return str(ipaddress.IPv4Address(ip))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        return ""


def verification_event(check_id: str) -> str:
    result = subprocess.run(
        [sys.executable, "-B", "-m", "modules.tsw_windows_wsl", "--check"],
        env={**os.environ, "TSW_WSL_CHECK_ID": check_id}, capture_output=True, timeout=85,
    )
    if result.returncode or result.stdout or len(result.stderr.splitlines()) != 1:
        return ""
    return result.stderr.decode("ascii").strip()


def snapshot(revision: str, check_id: str) -> dict:
    from .workspace import verify_packages

    verify_packages()
    systemd = Path("/proc/1/comm").read_text().strip() == "systemd"
    active = systemd and subprocess.run(
        ["/usr/bin/systemctl", "is-active", "--quiet", "incus.service"],
        capture_output=True, timeout=5,
    ).returncode == 0
    recovery, nodes = linux_state(revision, active)
    return dict(
        ubuntu=platform.freedesktop_os_release().get("VERSION_ID", ""),
        python=platform.python_version(), threads=len(os.sched_getaffinity(0)),
        memory=os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"),
        free=shutil.disk_usage(".").free, systemd=systemd, incus=active,
        recovery=recovery, nodes=nodes, address=address(), check_id=check_id,
        event=verification_event(check_id),
    )


if __name__ == "__main__":
    try:
        print(json.dumps(snapshot(*sys.argv[1:])), file=sys.stderr)
    except Exception:
        raise SystemExit(1) from None
