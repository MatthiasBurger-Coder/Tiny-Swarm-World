"""Interactive guest stages. Usable before the project environment exists."""
import os
from pathlib import Path
import subprocess
import sys

from . import workspace
from .access import binding

PROFILE = ("--service-profile", "service-access")
PREPARE = "./modules/tsw_native_linux/boostrap/prepare_linux.sh"
ENTRY = (".tiny-swarm-world/install-venv/bin/python", "-B", "-m", "modules.tsw_windows_wsl")


def qualify(revision: str) -> None:
    root = Path.cwd()
    workspace.require("wsl2" in Path("/proc/sys/kernel/osrelease").read_text().lower(), "Expected WSL2")
    workspace.verify_checkout(root, revision)
    manifest = root / ".tiny-swarm-world/wsl-host-binding/host-bindings.json"
    workspace.require(os.environ.get("TSW_HOST_BINDINGS_PATH") == str(manifest), "Unexpected binding")
    binding.verify(manifest.parent, os.environ["WSL_DISTRO_NAME"])


def run(*command: str) -> None:
    print("+", *command, flush=True)
    status = subprocess.run(command, check=False).returncode
    code = status if status >= 0 else 128 - status
    print(f"Exit {code}", flush=True)
    if code:
        raise SystemExit(code)


def main(mode: str, revision: str) -> None:
    if mode not in ("PreviewLinux", "PrepareLinux", "Install") or not sys.stdin.isatty():
        raise SystemExit("Select a Linux stage from an interactive terminal.")
    qualify(revision)
    if mode == "Install":
        workspace.verify_packages()
    run("/usr/bin/sudo", "-v")
    if mode == "PreviewLinux":
        run(PREPARE, "--dry-run", *PROFILE)
        return
    if mode == "PrepareLinux":
        # Linux owns individual package, Incus and network approvals.
        run(PREPARE, *PROFILE)
        return

    venv = Path.cwd() / ".tiny-swarm-world/install-venv"
    os.environ["PATH"] = f"{venv}/bin:{os.environ['PATH']}"
    os.environ["VIRTUAL_ENV"] = str(venv)
    run("./install.sh", "--preflight", *PROFILE)
    run("./install.sh", "--dry-run", *PROFILE)
    if input(f"Deploy service-access on {os.environ['WSL_DISTRO_NAME']} at {revision}? Type yes: ") != "yes":
        raise SystemExit(130)
    run("/usr/bin/sudo", "-v")
    qualify(revision)
    # The entry repeats host verification immediately before opening the intent.
    run(*ENTRY, "--live", "--approve-live")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (KeyboardInterrupt, EOFError):
        sys.exit(130)
    except (KeyError, OSError, ValueError, subprocess.SubprocessError):
        sys.exit("Linux stage blocked. Check the operator workspace, binding and prerequisites.")
