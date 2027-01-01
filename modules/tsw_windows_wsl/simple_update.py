"""Bind the Windows update request to one verified guest installation."""
from argparse import Namespace
import json
import os
from pathlib import Path
import sys

from . import stages, update, workspace
from .access import require


def _product_command(root, source, pin, correlation, command):
    request = Namespace(
        installation=root, source=source, target=pin, session_correlation=correlation,
        inventory=None, infrastructure=None, apply="--live" in command, resume="--recover" in command,
    )
    _, release, _ = update.prepare(request)
    if "--to" in command:
        require(command[command.index("--to") + 1] == release, "Wrong release")
    else:
        command = ["update", "--to", release, *command[1:]]
    return command


def main(argv: list[str]) -> None:
    try:
        installation, source, pin, link, inspection, *command = argv
        require(command[0] == "update", "Expected an update")
        root = Path(installation)
        distro = os.environ["WSL_DISTRO_NAME"]
        stages.qualify(os.environ["TSW_WSL_MANAGEMENT_REVISION"])
        workspace.verify_packages()
        workspace.verify_checkout(root, source, upgrade_source=source == workspace.ARCHIVED_EVIDENCE_REVISION)
        session = None
        if pin != "-":
            require(inspection == "approved", "Missing relay consent")
            correlation = None if link == "-" else link
            command = _product_command(root, source, pin, correlation, command)
            if correlation:
                session = (root, correlation)
        else:
            require(link == "-" and (command[1] == "--check" or "--all" in command
                                    or not command[1].startswith("-")), "Missing product pin")
            require("--live" not in command or inspection == "approved", "Missing relay consent")
        identity = update.verify_relay(distro) if inspection == "approved" else None
    except update.OBSERVATION_ERRORS:
        message = "Cannot verify the WSL installation, release or relay. Preserve the installation and journal."
        print(json.dumps({"status": "blocked", "diagnostics": [message]}) if "--json" in argv else message)
        raise SystemExit(1) from None

    os.environ["TSW_REPOSITORY_ROOT"] = installation
    os.environ.pop("TSW_INFRA_ROOT", None)
    if identity is not None:
        update.run_checked(command, distro, identity, session)
    else:
        from tiny_swarm_world.__main__ import cli

        cli(command)


if __name__ == "__main__":
    main(sys.argv[1:])
