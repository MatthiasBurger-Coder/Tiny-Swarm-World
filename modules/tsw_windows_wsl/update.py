"""Read-only WSL admission for the published prepared-Git product upgrade."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from tiny_swarm_world.infrastructure.adapters.lifecycle import release_policy as policy
from tiny_swarm_world.domain.lifecycle.product_upgrade import (
    SOURCE_RELEASE, TARGET_RELEASE, WSL_BETA_SOURCE,
)
from tiny_swarm_world.infrastructure.adapters.lifecycle.manifest import JsonManifestRepository
from tiny_swarm_world.infrastructure.adapters.lifecycle.profile_journal import read_checkpoint
from tiny_swarm_world.infrastructure.adapters.preflight.stdio_bridge import stdio_identity

from . import session_link, stages, workspace
from .access import install_units, require
from .experimental import PORTS


def revision_refusal(observed: str, *, successor: bool = False) -> str:
    try:
        successors = policy.reviewed_successors(windows=True)
    except ValueError:
        return "Release policy unavailable. Preserve the installation and journal."
    # Identify only reviewed commits. HEAD cannot establish the installed manifest version.
    label = {
        "a0b89db716e96b088a1d7405df738a92c02384aa": "package 0.6.3 (RC-6.3 tag a0b89db7)",
        "786b30f135a0504ba5ab13ef55bc3096c2506709": "package 0.6.3 (Beta-1 draft basis 786b30f1)",
        "1780746861b9e09ed3abf4717ee63229a1819a15": "package 0.6.3 (Beta-1 development, WSL controller 17807468)",
        "46071658a0773693b9205290183a2d02e144d55a": "package 0.6.3 (Beta-1 development, session helper 46071658)",
        "9d1de0ae3213804aefcc7bb6321134643ddf5c6f": "package 0.6.3 (Beta-1 development, #574 merge 9d1de0ae)",
        successors.target_revision: f"release {TARGET_RELEASE} (target checkout)",
    }.get(observed, "unknown revision")
    expected = (f"WSL update requires source {WSL_BETA_SOURCE.product.revision}."
                if successor else f"Prepared Git requires source {SOURCE_RELEASE} ({successors.source_revision}) -> "
                f"target {TARGET_RELEASE} ({successors.target_revision}).")
    return (
        f"Update blocked. Observed checkout HEAD: {label}. Manifest not checked. "
        f"{expected} No Windows or Linux changes. "
        "Preserve the original source checkout and journal. No downgrade."
    )


def unit_invocation(unit: str) -> str:
    require(install_units.systemctl("is-active", unit) == "active", "Inactive unit")
    invocation = install_units.systemctl("show", "-p", "InvocationID", "--value", unit)
    require(bool(re.fullmatch(r"[a-f0-9]{32}", invocation)) and invocation != "0" * 32,
            "Missing unit identity")
    return invocation


def verify_relay(distro: str) -> tuple[str, str, int]:
    require(bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", distro)), "Invalid distribution")
    install_units.check_transport()
    install_units.check_units()
    nodes = unit_invocation(install_units.START)
    require(install_units.systemctl("is-enabled", install_units.START) == "enabled", "Disabled node startup")

    # The installed node script is root-only. Never execute checkout code as root.
    def observe(*command: str) -> str:
        return subprocess.check_output(
            ["/mnt/c/Windows/System32/wsl.exe", "--distribution", distro, "--user", "root",
             "--cd", "/", "--exec", "/usr/bin/env", "-i", "LC_ALL=C", *command],
            stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True, timeout=10,
        ).strip()

    for path, content in install_units.unit_files().items():
        info = path.lstat()
        parent = path.parent.stat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022
                and path.resolve() == path and parent.st_uid == 0 and not parent.st_mode & 0o022,
                "Unsafe node startup file")
        require(observe("/usr/bin/sha256sum", str(path)).split()[0] == sha256(content).hexdigest(),
                "Changed node startup file")
    # The bridge remains in the management checkout when the CLI targets the installation.
    identity = stdio_identity(Path.cwd(), PORTS)
    if identity is None:
        raise ValueError("Stdio transport unavailable")
    return nodes, *identity


def recorded_version(root: Path, *, successor: str | None = None) -> str:
    manifest = JsonManifestRepository(root / ".tiny-swarm-world/installation/manifest.json").load().manifest
    if successor:
        executable = policy.reviewed_successors(windows=True).execution(successor)
        require(manifest is not None and manifest.host == "wsl2" and manifest.schema_version == 2
                and manifest.installation_profile is not None
                and (manifest.product == WSL_BETA_SOURCE.product
                     or (executable is not None and manifest.product == executable.product)),
                "Expected the pinned WSL installation")
        return manifest.product.release
    if manifest is None:
        return "unrecorded (Linux inventory or recovery journal required)"
    product = manifest.product
    successors = policy.reviewed_successors(windows=True)
    require(manifest.host == "wsl2" and (product.release, product.revision) in {
        (SOURCE_RELEASE, successors.source_revision), (TARGET_RELEASE, successors.target_revision),
    }, "Unsupported installation")
    return product.release


def target_release(args: argparse.Namespace) -> str:
    successors = policy.reviewed_successors(windows=True)
    if (args.source, args.target) == (successors.source_revision, successors.target_revision):
        require(args.session_correlation is None, "Unexpected session correlation")
        return TARGET_RELEASE
    require(args.source == WSL_BETA_SOURCE.product.revision
            and bool(re.fullmatch("[0-9a-f]{64}", args.session_correlation or ""))
            and not args.inventory, "Expected a linked WSL installation without adoption")
    matches = [item for item in successors.targets if item.product.revision == args.target]
    require(len(matches) == 1, "Unknown or ambiguous WSL successor")
    tag = matches[0].product.release
    require(successors.preview(tag) == matches[0], "Unreviewed WSL successor")
    if args.apply or args.resume:
        require(successors.execution(tag) == matches[0], "WSL successor is preview only")
    return tag


def verify_session(root: Path, distro: str, correlation: str) -> None:
    session_link.qualify_installation(root, distro)
    checkpoint = read_checkpoint(root)
    require(checkpoint is not None and len(checkpoint) > 0 and sha256(checkpoint).hexdigest() == correlation,
            "Creation commitment changed")


def prepare(args: argparse.Namespace) -> tuple[str, str, list[str]]:
    target = target_release(args)
    successor = args.source == WSL_BETA_SOURCE.product.revision
    require(not (args.resume and (args.inventory or args.infrastructure)), "Recovery uses pinned inputs")
    helper = Path.cwd()
    root = args.installation
    require(not root.is_relative_to(helper) and not helper.is_relative_to(root), "Separate checkouts required")
    if successor:
        revision = os.environ["TSW_WSL_MANAGEMENT_REVISION"]
        require(bool(re.fullmatch("[0-9a-f]{40}", revision)), "Invalid management revision")
        try:
            stages.qualify(revision)
        except workspace.CheckoutRevisionMismatch:
            raise ValueError("Management checkout changed") from None
        workspace.verify_packages()
        verify_session(root, os.environ["WSL_DISTRO_NAME"], args.session_correlation)
    else:
        workspace.verify_checkout(root, args.source, upgrade_source=True)
    current = recorded_version(root, successor=target if successor else None)
    if args.infrastructure:
        workspace.directory(args.infrastructure, private=True)
    if args.inventory:
        workspace.directory(args.inventory.parent)
        info = args.inventory.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                and not info.st_mode & 0o022, "Unsafe adoption inventory")
    command = ["product", "upgrade", "--to", target, "--live" if args.apply else "--preview", "--json"]
    if args.resume:
        command.append("--recover")
    if args.inventory:
        command.extend(["--adoption-manifest", str(args.inventory)])
    return current, target, command


OBSERVATION_ERRORS = (
    ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, RuntimeError, subprocess.SubprocessError,
)


def run_checked(command: list[str], distro: str, identity: tuple[str, str, int],
                session: tuple[Path, str] | None = None) -> None:
    from tiny_swarm_world.__main__ import cli

    succeeded = False
    try:
        cli(command)
        succeeded = True
    except SystemExit as error:
        succeeded = error.code in (0, None)
        raise
    finally:
        try:
            stable = os.environ.get("WSL_DISTRO_NAME") == distro and verify_relay(distro) == identity
        except OBSERVATION_ERRORS:
            stable = False
        if session:
            try:
                root, correlation = session
                verify_session(root, distro, correlation)
            except OBSERVATION_ERRORS:
                stable = False
        if not stable:
            reason = ("Linux may have committed. Inspect the journal before retrying."
                      if "--live" in command else "Preview cannot authorize an update.")
            scope = "Relay or session" if session else "Relay"
            print(f"{scope} ownership unverified. {reason}", file=sys.stderr, flush=True)
            if succeeded:
                sys.exit(1)


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("installation", type=Path)
    parser.add_argument("source")
    parser.add_argument("target")
    parser.add_argument("--inspect-relay", action="store_true", required=True)
    parser.add_argument("--session-correlation")
    parser.add_argument("--inventory", type=Path)
    parser.add_argument("--infrastructure", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    try:
        current, target, command = prepare(args)
        distro = os.environ["WSL_DISTRO_NAME"]
        identity = verify_relay(distro)
        successor = args.source == WSL_BETA_SOURCE.product.revision
        preview_only = successor and policy.reviewed_successors(windows=True).execution(target) is None
    except workspace.CheckoutRevisionMismatch as error:
        sys.exit(revision_refusal(error.observed, successor=args.source == WSL_BETA_SOURCE.product.revision))
    except OBSERVATION_ERRORS:
        sys.exit("Update blocked. Check source, inventory, relay ownership and original operation.")
    source = WSL_BETA_SOURCE.product.release if successor else SOURCE_RELEASE
    impact = ("Linux: initial preview only. Activation unavailable." if preview_only else
              "Linux: stage code, environment and configuration, retain component images.")
    print(f"Current manifest: {current}. Prepared Git source {source} ({args.source}) "
          f"-> target {target} ({args.target}).\n"
          f"Windows: inspect only. {impact}\n"
          "Preserve both checkouts, private state and journal for recovery. No automatic downgrade.",
          file=sys.stderr, flush=True)
    os.environ["TSW_REPOSITORY_ROOT"] = str(args.installation)
    os.environ.pop("TSW_INFRA_ROOT", None)
    if args.infrastructure:
        os.environ["TSW_INFRA_ROOT"] = str(args.infrastructure)
    session = (args.installation, args.session_correlation) if successor else None
    if args.apply:
        run_checked(["--preview" if value == "--live" else value for value in command], distro, identity, session)
    run_checked(command, distro, identity, session)


if __name__ == "__main__":
    main(sys.argv[1:])
