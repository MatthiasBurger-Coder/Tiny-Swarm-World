"""Install the pinned Incus packages on a clean Ubuntu host."""
from collections.abc import Callable
from pathlib import Path
import re
import os
import platform
from hashlib import sha256
from urllib.request import HTTPRedirectHandler, build_opener
import subprocess
import tempfile

from tiny_swarm_world.application.ports.native_preparation import HostPackagePreparationFailure, PreparationTargetSnapshot
from tiny_swarm_world.infrastructure.process import ProcessRunner
from tiny_swarm_world.infrastructure.process.runner import run_process

# SHA-256 from the signed Zabbly stable amd64 indexes for Noble and Resolute.
BASE = "https://pkgs.zabbly.com/incus/stable/pool/main/i/incus/"
VERSION = "7.8-ubuntu24.04-202612181622"
PACKAGES = {
    "incus": "358eb7f9174319846c704ff3ce8f6777e46158dd3a5e3e986de4cd9953537a6a",
    "incus-base": "97fd9b2a0fd81b2e54380b0b8a33f961cd444e7b68a748ed6f450a4b03c00479",
    "incus-client": "d852beec6a3d6947da8fc8c8e0273400c5531d0e439a67d9648e22baedf86dc7",
}
RESOLUTE = {
    "incus": "29479bc8e7e92ae820491a69e1a560c407084f06486b40aa6b8f05fb974ad968",
    "incus-base": "bbc6448928a74ec1f8f380342a7bff754b0378f825a0288633a8fe2f9c78c1b4",
    "incus-client": "e0cff057061e689963769bd8e4e9b44f720b0d28258d0f4c2f66b012c946320f",
}
RELEASES = {"24.04": (VERSION, PACKAGES), "26.04": ("7.8-ubuntu26.04-202612181627", RESOLUTE)}
APT = ("/usr/bin/apt-get", "--no-install-recommends", "--no-remove", "-o", "DPkg::Lock::Timeout=30")


def transaction(output: str, expected: str = VERSION) -> tuple[str, ...]:
    changes: dict[str, str] = {}
    configured = set()
    for line in output.splitlines():
        if line.startswith(("Remv ", "Purg ")):
            raise RuntimeError("Package removal is outside guided setup.")
        if line.startswith("Conf "):
            configured.add(line.split()[1])
        if not line.startswith("Inst "):
            continue
        parsed = re.match(r"Inst ([a-z0-9+.-]+) (?:\[([^]]+)\] )?\(([a-zA-Z0-9.:+~_-]+)(?: |\))", line)
        if not parsed:
            raise RuntimeError("Cannot verify the Incus transaction.")
        name, prior, version = parsed.groups()
        # Noble installs libevent via gnutls-bin and updates the matching core library.
        if name in changes or (prior and name != "libevent-core-2.1-7t64"):
            raise RuntimeError("Unexpected upgrade in the Incus transaction.")
        changes[name] = version
    if configured != changes.keys():
        raise RuntimeError("Unexpected package configuration in the Incus transaction.")
    if ("libevent-core-2.1-7t64" in changes and
            changes.get("libevent-2.1-7t64") != changes["libevent-core-2.1-7t64"]):
        raise RuntimeError("Unexpected libevent dependency change.")
    if not all(changes.get(name) == "1:" + expected for name in PACKAGES):
        raise RuntimeError("APT did not select the complete pinned Incus release.")
    return tuple(f"{name}={version}" for name, version in sorted(changes.items()))


def privileged(*args: str, timeout: int = 60) -> str:
    return run_process(
        ("/usr/bin/sudo", "-n", "/usr/bin/env", "LC_ALL=C", "DEBIAN_FRONTEND=noninteractive", *args),
        stdin=subprocess.DEVNULL, stderr=subprocess.STDOUT, stdout=subprocess.PIPE, text=True, timeout=timeout, check=True,
    ).stdout


def install(folder: Path, check: Callable[[], None], release: str = "24.04") -> None:
    run_process(("/usr/bin/sudo", "-v"), check=True)
    # Copy into a root-only directory and authenticate those exact files before APT opens them.
    root = privileged("/usr/bin/mktemp", "-d", "/var/cache/tsw-incus.XXXXXXXXXX").strip()
    if not re.fullmatch(r"/var/cache/tsw-incus\.[a-zA-Z0-9]{10}", root):
        raise RuntimeError("Cannot qualify private package storage.")
    version, packages = RELEASES[release]
    paths = []
    try:
        for name, digest in packages.items():
            dest = f"{root}/{name}.deb"
            paths.append(dest)
            privileged("/usr/bin/install", "-m", "0600", str(folder / (name + ".deb")), dest)
            if privileged("/usr/bin/sha256sum", dest).split()[0] != digest:
                raise RuntimeError("Incus package checksum mismatch.")
        plan = transaction(privileged(*APT, "--simulate", "install", *paths), version)
        print("Install Incus 7.8 directly. The package starts the local daemon.")
        print("Dependencies will be explicitly installed at these versions.")
        print("Proposed packages:", ", ".join(plan))
        if input("Install exactly these packages? Type yes: ") != "yes":
            raise KeyboardInterrupt
        check()
        run_process(("/usr/bin/sudo", "-v"), check=True)
        paths_and_versions = [*paths, *(item for item in plan if item.partition("=")[0] not in packages)]
        if transaction(privileged(*APT, "--simulate", "install", *paths_and_versions), version) != plan:
            raise RuntimeError("APT plan changed. Review it again.")
        privileged(*APT, "--yes", "install", *paths_and_versions, timeout=1800)
    finally:
        try:
            if paths:
                privileged("/usr/bin/rm", "-f", "--", *paths)
            privileged("/usr/bin/rmdir", root)
        except subprocess.SubprocessError:
            print(f"Check temporary package cleanup in {root}.")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def download(url: str, dest: Path, expected: str) -> None:
    digest = sha256()
    with build_opener(_NoRedirect()).open(url, timeout=60) as response, dest.open("xb") as target:
        while chunk := response.read(1024 * 1024):
            if target.tell() + len(chunk) > 256 * 1024 * 1024:
                raise RuntimeError("Incus archive exceeds download limit.")
            target.write(chunk)
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise RuntimeError("Incus package checksum mismatch.")


def require_clean() -> str:
    release = platform.freedesktop_os_release()
    if (release.get("ID") != "ubuntu" or release.get("VERSION_ID") not in RELEASES
            or platform.machine() != "x86_64"):
        raise RuntimeError("Provision Incus 7.8 for this Ubuntu release before continuing.")
    if any(os.path.lexists(path) for path in ("/var/lib/incus", "/usr/bin/incus", "/run/incus/unix.socket")):
        raise RuntimeError("Existing Incus state detected. Preserve it and review the installation.")
    return release["VERSION_ID"]


def provision(check: Callable[[], None]) -> None:
    release = require_clean()
    version, packages = RELEASES[release]

    def fresh() -> None:
        check()
        if require_clean() != release:
            raise RuntimeError("Ubuntu release changed.")

    fresh()
    if input(f"Download three checksum-pinned {version} packages from {BASE}? Type yes: ") != "yes":
        raise KeyboardInterrupt
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for name, digest in packages.items():
            download(BASE + f"{name}_{version}_amd64.deb", folder / (name + ".deb"), digest)
        fresh()
        install(folder, fresh, release)


def check_installed(runner: ProcessRunner) -> None:
    result = runner.run_text(("dpkg-query", "--show", "--showformat=${Version}\\n", "--", *PACKAGES), timeout=10.0)
    versions = result.stdout.splitlines()
    if (result.returncode or len(versions) != len(PACKAGES) or len(set(versions)) != 1
            or not re.fullmatch(r"(?:[0-9]+:)?7\.8(?:-[a-zA-Z0-9.+-]+)?", versions[0])):
        print("Existing Incus installation preserved. Provision matching Incus 7.8 packages before continuing.")
        raise RuntimeError("Unexpected Incus version.")


def prepare(packages: tuple[str, ...], snapshot: object, target: PreparationTargetSnapshot | None,
            missing: Callable[[tuple[str, ...]], tuple[str, ...]]) -> tuple[str, ...]:
    def verify() -> None:
        if not target or target() != snapshot or missing(packages) != packages:
            raise RuntimeError("Target changed. Review prerequisites again.")

    try:
        provision(verify)
        remaining = missing(packages)
        if "incus" in remaining:
            raise RuntimeError("Incus installation incomplete.")
        return remaining
    except (EOFError, OSError, RuntimeError, subprocess.SubprocessError):
        print("Check the Incus 7.8 packages, host state and APT access before retrying.")
        raise HostPackagePreparationFailure("apt_install", 1, "Incus preparation failed.") from None
