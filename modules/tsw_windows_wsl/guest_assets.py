"""Pinned prerequisites for the dedicated guided WSL guest only."""
from collections.abc import Callable
from hashlib import sha256
from ipaddress import IPv4Interface
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


IMAGE = "f8f89f8e620d9b82647acc071ddf31c06ca64ed6e732bb2ddd1c2066632bfb84"
BASE = "https://images.linuxcontainers.org/images/ubuntu/noble/amd64/default/20261231_07:42/"
FILES = {
    "incus.tar.xz": "9f0e813bd6b42e39ca5e118b811c1db34830fb3151fbe88df94d62ff0a3c61dc",
    "rootfs.squashfs": "516409954d8f5afbfdc17df3d93c084d9d7a391b5ae30f0e56b1e66add351ce6",
}
ALIAS = "ubuntu-24.04"
CLI = ("/usr/bin/incus", "--force-local")


def require(ok: bool, message: str) -> None:
    if not ok:
        raise SystemExit(message)


class _Mirrors(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        require(dest.scheme == "https" and (dest.hostname or "").endswith(".images.linuxcontainers.org")
                and req.full_url.startswith(BASE) and dest.path == urlsplit(req.full_url).path,
                "Unexpected download redirect. Check the approved asset source.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str, path: Path, expected: str) -> None:
    digest = sha256()
    with build_opener(_Mirrors()).open(url, timeout=60) as response, path.open("xb") as target:
        while chunk := response.read(1024 * 1024):
            require(target.tell() + len(chunk) <= 256 * 1024 * 1024, "Download exceeds the asset limit.")
            digest.update(chunk)
            target.write(chunk)
    require(digest.hexdigest() == expected, f"Checksum mismatch for {path.name}. Stop and review the pinned release.")


def incus(*args: str) -> str:
    return subprocess.check_output(
        (*CLI, *args), text=True, timeout=300, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C", "INCUS_CONF": "/proc/self"},
    )


def inventory(path: str) -> list:
    data = json.loads(incus("query", "/1.0/" + path))
    require(isinstance(data, list), "Unable to verify the local Incus inventory.")
    return data


def inspect_guest() -> tuple[str, bool]:
    release = platform.freedesktop_os_release()
    require(os.environ.get("WSL_DISTRO_NAME") == "TSW-Ubuntu" and platform.machine() == "x86_64"
            and release.get("ID") == "ubuntu" and release.get("VERSION_ID") == "24.04",
            "Use the dedicated Ubuntu 24.04 amd64 WSL guest.")
    versions = incus("version").splitlines()
    version = "7.8"
    if versions != [f"Client version: {version}", f"Server version: {version}"]:
        raise SystemExit("Incus client and server 7.8 required. Preserve the existing installation.")
    require(inventory("projects") == ["/1.0/projects/default"] and not inventory("instances?project=default"),
            "Existing Incus workloads or projects detected. Preserve the guest and inspect ownership.")
    aliases = inventory("images/aliases?recursion=1&project=default")
    require(all(isinstance(a, dict) and isinstance(a.get("name"), str) for a in aliases),
            "Check the local Incus image inventory.")
    found = [a for a in aliases if a["name"] == ALIAS]
    require(not found or (len(found) == 1 and found[0].get("type") == "container" and found[0].get("target") == IMAGE),
            "The local ubuntu-24.04 alias differs from the approved image. Preserve it and review the fingerprint.")
    return version, bool(found)


def check_resources() -> None:
    pools = inventory("storage-pools?recursion=1")
    require(len(pools) == 1 and pools[0]["name"] == "default" and pools[0]["driver"] == "dir"
            and pools[0]["status"] == "Created"
            and pools[0]["config"] == {"source": "/var/lib/incus/storage-pools/default"},
            "Preserve the existing Incus storage pool and inspect its configuration.")
    networks = [n for n in inventory("networks?recursion=1&project=default") if n["managed"]]
    require(len(networks) == 1 and networks[0]["name"] == "incusbr0" and networks[0]["type"] == "bridge"
            and networks[0]["status"] == "Created" and networks[0].get("project") == "default",
            "Check the prepared Incus bridge before changing the guest.")
    config = networks[0]["config"]
    gateway = IPv4Interface(config["ipv4.address"])
    require(gateway.ip.is_private and gateway.ip == gateway.network.network_address + 1
            and config == {"ipv4.address": str(gateway), "ipv4.dhcp": "true",
                       "ipv4.nat": "true", "ipv6.address": "none"},
            "Preserve the existing Incus network settings.")


def check_empty_daemon() -> None:
    server = json.loads(incus("query", "/1.0"))["environment"]
    require(server["server_clustered"] is False and server["project"] == "default",
            "The Incus daemon must be standalone in the default project.")
    profiles = inventory("profiles?recursion=1&project=default")
    expected = {
        "default": ({}, {}),
        "docker-swarm-manager": ({}, {}),
        "docker-swarm": (
            {"security.nesting": "true", "security.syscalls.intercept.mknod": "true",
             "security.syscalls.intercept.setxattr": "true"},
            {"eth0": {"name": "eth0", "network": "incusbr0", "type": "nic"},
             "root": {"path": "/", "pool": "default", "type": "disk"}},
        ),
    }
    require(len(profiles) == len(expected) and
            {p["name"]: (p["config"], p["devices"]) for p in profiles} == expected,
            "Incus profiles differ from the prepared guest.")
    check_resources()
    require(not inventory("storage-pools/default/volumes?project=default")
            and not inventory("images?project=default"),
            "Incus resources differ from fresh preparation. Preserve the daemon and review its inventory.")


def import_image(check: Callable[[], None]) -> None:
    if input(f"Download Ubuntu Noble from {BASE} and import local:{ALIAS} ({IMAGE})? Type yes: ") != "yes":
        raise SystemExit(130)
    with tempfile.TemporaryDirectory() as tmp:
        paths = [Path(tmp) / name for name in FILES]
        combined = sha256()
        for path in paths:
            download(BASE + path.name, path, FILES[path.name])
            with path.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    combined.update(chunk)
        require(combined.hexdigest() == IMAGE, "Combined Incus image fingerprint mismatch.")
        check()
        incus("--project", "default", "image", "import", *map(str, paths), "--alias", ALIAS)


def ensure(revalidate: Callable[[], None]) -> None:
    try:
        version, present = inspect_guest()

        def unchanged() -> None:
            revalidate()
            require(inspect_guest() == (version, present), "Incus state changed. Review prerequisites again.")

        if not present:
            check_empty_daemon()

        def before_change() -> None:
            unchanged()
            check_empty_daemon()

        if not present:
            import_image(before_change)
            require(inspect_guest() == (version, True), "Verify the imported ubuntu-24.04 fingerprint.")
        revalidate()
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        raise SystemExit("Check the pinned guest downloads, Incus inventory and package state before retrying.") from error
