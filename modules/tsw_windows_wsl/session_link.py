"""Read-only admission of a retained installation for WSL sessions only."""
from hashlib import sha256
import os
from pathlib import Path
import stat
import sys

from . import stages, workspace
from .access import binding

LEGACY_REVISION = "1780746861b9e09ed3abf4717ee63229a1819a15"


def qualify_installation(root: Path, distro: str) -> None:
    helper = Path.cwd()
    if (not root.is_absolute() or root.resolve(strict=True) != root
            or root.is_relative_to(helper) or helper.is_relative_to(root)
            or distro != os.environ["WSL_DISTRO_NAME"]):
        raise ValueError("Expected distinct physical installation and session checkouts")
    workspace.verify_checkout(root, LEGACY_REVISION)
    state = root / ".tiny-swarm-world"
    workspace.directory(state, private=True)
    workspace.directory(state / "installation", private=True)
    binding.verify(state / "wsl-host-binding", distro)
    for name in ("profile-operation.json", "manifest.json"):
        info = (state / "installation" / name).lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or not 0 < info.st_size <= 4194304):
            raise ValueError("Unsafe retained installation state")


def linked_creation(root: Path, lease, expected: str | None = None, *, controller=LEGACY_REVISION):
    """Check original TSW commitment under its own lease. No setup or recovery."""
    from . import recovery
    from tiny_swarm_world.infrastructure.adapters.lifecycle.profile_journal import read_checkpoint

    lease.require_active()
    before = read_checkpoint(root)
    # A product switch cannot inherit the original task's authorization.
    # Refuse even a partially switched checkout with the old manifest still present.
    state_root = root / ".tiny-swarm-world"
    if any(path.exists() or path.is_symlink() for path in (
            state_root / "installation/product-upgrade.json", state_root / "product/active")):
        from tiny_swarm_world.infrastructure.composition_product import inspect_wsl_product_transition

        try:
            inspect_wsl_product_transition(root, lease)
        except (OSError, ValueError, RuntimeError):
            raise ValueError("Unverified product transition blocks session authorization") from None
        raise ValueError("Verified product transition requires separate session authorization")
    state, checkpoint = recovery.inspect_creation(root, controller)
    if (state != "committed" or checkpoint is None or before is None
            or checkpoint.intent.profile.product_source_revision != controller
            or checkpoint.intent.profile.profile is None or checkpoint.instance_uuid is None):
        raise ValueError("Original committed installation required")
    # The complete private journal includes the manifest commitment and owned UUIDs.
    correlation = sha256(before).hexdigest()
    if before != read_checkpoint(root) or (expected is not None and correlation != expected):
        raise ValueError("Retained installation changed")
    lease.require_active()
    return checkpoint, correlation


def preview(revision: str, distro: str, repository: str, option: str = "") -> None:
    stages.qualify(revision)
    workspace.verify_packages()
    from . import recovery

    root = Path(repository)
    platform = root == Path.cwd()
    if platform:
        if option != "--include-services" or revision == LEGACY_REVISION or distro != os.environ["WSL_DISTRO_NAME"]:
            raise ValueError("Current installation requires explicit service enrollment")
    else:
        qualify_installation(root, distro)
    controller = revision if platform else LEGACY_REVISION
    with recovery.JsonInstallationOperationLock(root).exclusive("platform") as lease:
        checkpoint, correlation = linked_creation(root, lease, controller=controller)
        if option:
            if option != "--include-services":
                raise ValueError("Invalid preview")
            from .session_services import Manager
            correlation += " " + Manager(checkpoint, lease, platform=platform).pin()[0]
    print(f"{controller} {correlation}", file=sys.stderr)


if __name__ == "__main__":
    try:
        preview(*sys.argv[1:])
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        sys.exit("Session enrollment refused. Check the original checkout, binding and commitment.")
