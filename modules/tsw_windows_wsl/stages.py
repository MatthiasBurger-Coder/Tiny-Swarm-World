"""Interactive guest stages. Usable before the project environment exists."""
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import threading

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


def run(*command: str, guided_preview: bool = False) -> None:
    print("+", *command, flush=True)
    if command[0] == PREPARE:
        env = {**os.environ, "TSW_WSL_PREPARATION": "1"}
        if guided_preview:
            env["TSW_GUIDED_PREPARATION_PREVIEW"] = "1"
        status = subprocess.run(command, check=False, env=env).returncode
        if guided_preview and status == 20:
            print("Prerequisites pending. Review the Linux preparation plan before installation.")
            return
    else:
        status = subprocess.run(command, check=False).returncode
    code = status if status >= 0 else 128 - status
    print(f"Exit {code}", flush=True)
    if code:
        raise SystemExit(code)


def _renew_sudo(stop: threading.Event) -> None:
    while not stop.wait(120):
        try:
            result = subprocess.run(
                ("/usr/bin/sudo", "-n", "-v"), check=False, timeout=10,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env={"PATH": "/usr/bin:/bin", "LANG": "C"},
            )
            if result.returncode == 0:
                continue
        except (OSError, subprocess.SubprocessError):
            pass
        print("Sudo renewal stopped. Privileged checks may require recovery.", file=sys.stderr)
        return


def _run_live(*extra: str) -> None:
    # Keep the interactive ticket in this terminal while the guest CLI runs.
    stop = threading.Event()
    worker = threading.Thread(target=_renew_sudo, args=(stop,), daemon=True)
    worker.start()
    try:
        run(*ENTRY, "--live", "--approve-live", *extra)
    finally:
        stop.set()
        worker.join()


def installation_state(revision: str):
    # Preparation runs with system Python before dependencies exist.
    from .recovery import decision
    return decision(revision)


def reconcile(mode: str, revision: str) -> bool:
    state, checkpoint = installation_state(revision)
    if state == "committed":
        print("Linux installation already committed. No setup executed.")
        return True
    if state == "absent":
        if mode in ("Install", "GuidedInstall"):
            return False
        raise SystemExit("No Linux intent. Review preparation and explicitly select -Install.")
    if mode not in ("Repair", "GuidedInstall"):
        raise SystemExit("Incomplete Linux intent. Review -Repair on the original revision.")
    action = ("verify the existing deployment and finish its commit marker" if state == "complete-marker"
              else "resume the original service-access setup, including pending node and deployment changes")
    print(f"TSW will {action} on {os.environ['WSL_DISTRO_NAME']} at {revision}. "
          f"Stage {checkpoint.stage}, pending {checkpoint.pending_action or 'none'}. No reset or import.")
    if input("Type recover to approve this plan: ") != "recover":
        raise SystemExit(130)
    run("/usr/bin/sudo", "-v")
    qualify(revision)
    if installation_state(revision) != (state, checkpoint):
        raise SystemExit("Recovery plan changed. Review again.")
    _run_live("--recover")
    require_completion(revision)
    return True


def require_completion(revision: str) -> None:
    if installation_state(revision)[0] != "committed":
        raise SystemExit("Linux commitment unverified. Preserve state and inspect -Resume.")


def pending_guest_asset() -> str | None:
    """Check operator-supplied assets without loading installer dependencies or secrets."""
    if not any(os.access(node, os.X_OK) and node.is_file() for node in
               (workspace.operator_home() / ".local/bin/node", Path("/usr/bin/node"))):
        return "Linux Node"
    if not shutil.which("node.exe") or not shutil.which("wslpath"):
        return "Windows Node interop"
    config = Path.cwd() / ".tiny-swarm-world/local/live-installation.env"
    if not config.exists():
        return "private installer configuration"
    workspace.directory(config.parent, private=True)
    info = config.lstat()
    workspace.require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                      and not info.st_mode & 0o077 and info.st_nlink == 1, "Unsafe installer configuration")
    if not info.st_size:
        return "private installer configuration"
    if not Path("/usr/bin/incus").is_file():
        return "Incus"
    image = subprocess.run(("/usr/bin/incus", "image", "info", "local:ubuntu-24.04"),
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=10, check=False)
    if image.returncode:
        print(f"Cannot access local Incus image ubuntu-24.04 (exit {image.returncode})", file=sys.stderr)
        raise SystemExit(1)
    return None


def main(mode: str, revision: str) -> None:
    if mode == "Bind":
        from .guest_node import ensure_node

        root = Path.cwd()
        workspace.require("wsl2" in Path("/proc/sys/kernel/osrelease").read_text().lower(), "Expected WSL2")
        workspace.verify_checkout(root, revision)
        workspace.check_state(root)
        if not sys.stdin.isatty():
            raise SystemExit("Use an interactive console for guest setup.")
        ensure_node()
        binding.prepare(root, os.environ["WSL_DISTRO_NAME"], apply=True)
        qualify(revision)
        return
    if mode == "GuestPrerequisites":
        qualify(revision)
        pending = pending_guest_asset()
        if pending:
            print(f"Waiting for {pending}", flush=True)
            raise SystemExit(20)
        return
    if mode == "ValidateConfiguration":
        qualify(revision)
        workspace.verify_packages()
        from .setup_credentials import installer_exports

        installer_exports()
        return
    deployments = ("Install", "GuidedInstall", "Resume", "Repair")
    if mode not in ("PreviewLinux", "PrepareLinux", *deployments) or not sys.stdin.isatty():
        raise SystemExit("Select a Linux stage from an interactive terminal.")
    qualify(revision)
    if mode in deployments:
        workspace.verify_packages()
        if reconcile(mode, revision):
            return
        if mode == "GuidedInstall":
            from .guest_assets import ensure
            from .setup_credentials import prepare_guided_credentials

            def revalidate() -> None:
                qualify(revision)
                if installation_state(revision)[0] != "absent":
                    raise SystemExit("Installation changed. Preserve the journal and review setup again.")

            ensure(revalidate)
            prepare_guided_credentials()
    run("/usr/bin/sudo", "-v")
    if mode == "PreviewLinux":
        run(PREPARE, "--dry-run", *PROFILE, guided_preview=True)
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
    if installation_state(revision)[0] != "absent":
        raise SystemExit("Installation changed during preview. Inspect -Resume.")
    _run_live()
    require_completion(revision)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (KeyboardInterrupt, EOFError):
        sys.exit(130)
    except (KeyError, OSError, ValueError, subprocess.SubprocessError):
        sys.exit("Linux stage blocked. Check the operator workspace, binding and prerequisites.")
