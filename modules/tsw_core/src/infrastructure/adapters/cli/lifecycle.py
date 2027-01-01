"""Read-only lifecycle CLI, intentionally preceding all runtime composition."""
from argparse import Namespace
import json
import os
from pathlib import Path

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.infrastructure.composition import build_installation_lifecycle_service


async def _run_update_check(args: Namespace) -> None:
    from tiny_swarm_world.infrastructure.composition import build_product_upgrade

    try:
        lifecycle = build_installation_lifecycle_service()
        service = build_product_upgrade(lifecycle=lifecycle)
        result = await service.check(lifecycle.catalog)
    except LifecycleStateError as error:
        result = {"status": "blocked", "diagnostics": [str(error)]}
    except (OSError, ValueError):
        result = {"status": "blocked", "diagnostics": ["Cannot verify installation inventory or update metadata."]}
    print(json.dumps(result, sort_keys=True, indent=None if args.json else 2))
    if result.get("product", {}).get("status") != "preview":
        raise SystemExit(1)


async def run_lifecycle_inspection(args: Namespace) -> None:
    if args.workflow_namespace == "update":
        await _run_update(args)
        return
    if args.product_upgrade_command:
        from tiny_swarm_world.infrastructure.adapters.cli.product_upgrade import run_product_upgrade

        await run_product_upgrade(args)
        return
    if args.component_update_command:
        from tiny_swarm_world.infrastructure.adapters.cli.component_updates import run_component_updates

        await run_component_updates(args)
        return
    try:
        result = build_installation_lifecycle_service().inspect()
    except LifecycleStateError as error:
        print(json.dumps({"status": "blocked", "diagnostics": [str(error)]}))
        raise SystemExit(1) from None
    if args.workflow_namespace == "product":
        result.pop("catalog")
    else:
        manifest = result["manifest"]
        selected = set() if manifest is None else set(manifest["resolved_services"])
        for service in result["catalog"]["services"]:
            service["installation_state"] = ("unknown" if manifest is None else
                                             "installed" if service["service_id"] in selected else "uninstalled")
    if args.json:
        print(json.dumps(result, sort_keys=True))
    else:
        print(json.dumps(result, indent=2, sort_keys=True))


async def _run_update(args: Namespace) -> None:
    # An installed management CLI can be invoked from the installation checkout.
    root = Path.cwd()
    bind = "TSW_REPOSITORY_ROOT" not in os.environ and (root / ".tiny-swarm-world/installation/manifest.json").is_file()
    if bind:
        os.environ["TSW_REPOSITORY_ROOT"] = str(root)
    try:
        if args.check:
            await _run_update_check(args)
        elif args.workflow_action is None:
            from tiny_swarm_world.infrastructure.adapters.cli.simple_product import run_simple_product

            await run_simple_product(args)
        else:
            from tiny_swarm_world.infrastructure.adapters.cli.simple_components import run_simple_components

            await run_simple_components(args)
    finally:
        if bind:
            os.environ.pop("TSW_REPOSITORY_ROOT", None)
