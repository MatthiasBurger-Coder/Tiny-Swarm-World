"""Qualify the WSL2 operator workspace before Linux package preparation."""
from importlib.util import find_spec
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import sys
import tempfile


class WorkspaceError(ValueError):
    """Only fixed, non-sensitive diagnostics may cross the wrapper boundary."""


def require(condition, message):
    if not condition:
        raise WorkspaceError(message)


def command(*args, timeout=30):
    return subprocess.check_output(
        args, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        env={"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
             "GIT_TERMINAL_PROMPT": "0"}, timeout=timeout, text=True,
    ).strip()


def operator_home():
    home = Path(pwd.getpwuid(os.geteuid()).pw_dir)
    require(os.geteuid() != 0 and home.parent == Path("/home"), "Expected non-root operator under /home")
    return home


def directory(path, *, private=False):
    home = operator_home()
    uid = os.geteuid()
    require(path.is_relative_to(home)
            and path.resolve(strict=True) == path, "Expected a physical operator home path")
    for parent in (path, *path.parents):
        info = parent.stat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == uid and not info.st_mode & 0o022,
                "Unsafe workspace directory or owner")
        if parent == home:
            break
    if private:
        require(stat.S_IMODE(path.stat().st_mode) == 0o700, "Expected private state directory")
    require(command("/usr/bin/findmnt", "-n", "-o", "FSTYPE", "-T", path) == "ext4",
            "Expected Linux ext4 storage")


def probe(path, minimum=0):
    require(shutil.disk_usage(path).free >= minimum, "Insufficient guest disk space")
    with tempfile.NamedTemporaryFile(dir=path, prefix=".tsw-probe-") as stream:
        os.fchmod(stream.fileno(), 0o600)
        info = os.fstat(stream.fileno())
        require(info.st_uid == os.geteuid() and stat.S_IMODE(info.st_mode) == 0o600,
                "Guest file permissions are ineffective")
        stream.write(b"probe")
        stream.flush()
        os.fsync(stream.fileno())


def check_state(root, *, create=False):
    directory(root)
    state = root / ".tiny-swarm-world"
    if create:
        state.mkdir(mode=0o700, exist_ok=True)
    for path in (state, state / "wsl-host-binding", state / "installation",
                 root / ".tiny-swarm", root / ".tiny-swarm/secrets"):
        if os.path.lexists(path):
            directory(path, private=True)
            probe(path)


def tls_root():
    state = os.environ.get("XDG_STATE_HOME") or str(operator_home() / ".local/state")
    return Path(os.environ.get("TSW_LOCAL_TLS_STATE_ROOT") or Path(state) / "tiny-swarm-world/tls/traefik")


def check_tls(path):
    # Before installation the issuer directory may not exist yet.
    require(path.is_relative_to(operator_home()) and ".." not in path.parts
            and path.resolve() == path, "Invalid TLS directory")
    while not os.path.lexists(path):
        require(path != path.parent, "Invalid TLS directory")
        path = path.parent
    directory(path)
    probe(path)


def verify_packages():
    for package, directory_name in (("tiny_swarm_world", "modules/tsw_core/src"),
                                    ("tsw_core", "modules/tsw_core"),
                                    ("modules.tsw_windows_wsl", "modules/tsw_windows_wsl")):
        spec = find_spec(package)
        expected = Path.cwd() / directory_name / "__init__.py"
        require(spec and spec.origin and Path(spec.origin).resolve() == expected, "Unexpected package origin")


def verify_checkout(root, revision):
    directory(root)
    directory(root / ".git")
    git = ("/usr/bin/git", "--no-optional-locks", "-C", root, "-c", "core.fsmonitor=false")
    require(command(*git, "rev-parse", "--show-toplevel") == str(root)
            and command(*git, "rev-parse", "--verify", "HEAD") == revision, "Guest checkout revision mismatch")
    require(not command(*git, "status", "--porcelain", "--untracked-files=normal"), "Dirty guest checkout")
    for name in (".tiny-swarm-world", ".tiny-swarm"):
        require(not command(*git, "ls-files", "--", name)
                and command(*git, "check-ignore", "--", name + "/") == name + "/", "Unsafe Git state exclusion")


def stage(root, revision, minimum, source):
    require(re.fullmatch("[0-9a-f]{40}", revision) and minimum > 0, "Invalid workspace inputs")
    directory(root.parent)
    probe(root.parent, minimum)
    if not os.path.lexists(root):
        mapped = Path(command("/usr/bin/wslpath", "-u", source))
        with tempfile.TemporaryDirectory(dir=root.parent) as temp:
            checkout = Path(temp) / "checkout"
            command("/usr/bin/git", "clone", "--no-local", "--depth=1", "--no-tags",
                    "--", mapped.as_uri(), checkout, timeout=300)
            verify_checkout(checkout, revision)
            require(not os.path.lexists(root), "Workspace appeared during staging")
            checkout.rename(root)
    verify_checkout(root, revision)
    probe(root, minimum)
    check_state(root, create=True)
    check_tls(tls_root())


def main(distro, user, repository, revision, minimum, source):
    require(os.environ.get("WSL_DISTRO_NAME") == distro
            and "wsl2" in Path("/proc/sys/kernel/osrelease").read_text().lower()
            and pwd.getpwuid(os.geteuid()).pw_name == user, "Unexpected WSL2 guest or operator")
    os.umask(0o077)
    stage(Path(repository), revision, int(minimum), source)
    print(f"Workspace qualified at {revision} (ext4, operator, capacity, 0600)")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except WorkspaceError as error:
        sys.exit(str(error))
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        sys.exit("Workspace blocked. Check storage, Git and guest prerequisites.")
