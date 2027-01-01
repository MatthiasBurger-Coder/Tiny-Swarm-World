"""Simple application update transport over the Classic planner and journal."""
from argparse import Namespace
import json
import sys
from typing import Any

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.application.services.component_execution import ComponentReview, review_component_update
from tiny_swarm_world.application.services.component_updates import ComponentUpdateService
from tiny_swarm_world.domain.lifecycle.selection import SelectionError
from tiny_swarm_world.domain.lifecycle.update_planning import UninstalledServiceError
from tiny_swarm_world.infrastructure import composition
from tiny_swarm_world.infrastructure.adapters.cli.consent import _live_consent_from_args
from tiny_swarm_world.infrastructure.adapters.cli.portainer_upgrade import portainer_preview


def _preview(review: ComponentReview) -> dict[str, Any]:
    result = review.selection.plan.model_dump(mode="json")
    result["exclusions"] = [item.model_dump(mode="json") for item in review.selection.exclusions]
    result["direction"] = "recover" if review.recovery else "apply"
    if result["status"] == "blocked" and not result["diagnostics"]:
        result["diagnostics"] = [f"{item.service_id}: {item.reason}" for item in review.selection.exclusions]
    previous = review.previous
    if previous is not None and (review.recovery or not previous.settled):
        stages = tuple(reversed(previous.stages)) if review.recovery else previous.stages
        result["stages"] = [
            {"service_id": stage.service_id, "component_id": stage.component_id, "outcome": stage.outcome,
             "from": (stage.target if review.recovery else stage.source).model_dump(mode="json"),
             "to": (stage.source if review.recovery else stage.target).model_dump(mode="json")}
            for stage in stages
        ]
        if review.recovery:
            result.pop("services")
            result["dependency_order"].reverse()
            result["recovery_limit"] = "Only original pinned images can be restored. Image rollback cannot restore persistent data."
    return result


async def _run(args: Namespace) -> dict[str, Any]:
    from tiny_swarm_world.infrastructure.adapters.cli.parser import _node_provider_request_from_args

    lifecycle = composition.build_installation_lifecycle_service()
    if args.workflow_action == "portainer":
        result = portainer_preview(lifecycle, target=args.to, recovery=args.recover)
        if args.live:
            result.update(status="blocked", diagnostics=[
                "Portainer requires the dedicated cold backup and recovery workflow. No update started."])
        return result

    planning = ComponentUpdateService(lifecycle.manifests, lifecycle.catalog)
    journal = composition.build_component_update_journal(lifecycle)
    name = None if args.workflow_action == "--all" else args.workflow_action
    review = review_component_update(planning, journal, name, args.to, recovery=args.recover)
    preview = _preview(review)
    if not args.live or preview["status"] == "blocked":
        return preview
    print(json.dumps(preview, sort_keys=True, indent=2), file=sys.stderr, flush=True)
    consent = _live_consent_from_args(args)
    if not consent.accepted:
        return {"status": "refused", "diagnostics": list(consent.missing_reasons)}
    executor = composition.build_component_update_execution(lifecycle, _node_provider_request_from_args(args))
    result = await executor.run(review.selection.plan.requested_services, args.to, consent=consent,
                                recovery=args.recover, review=review)
    preview.pop("execution")
    preview.update(result)
    if result["status"] in {"partial", "failed"}:
        preview["recovery"] = "Preserve the component journal and inspect runtime and installation state."
        try:
            review_component_update(planning, journal, name, None, recovery=True)
        except LifecycleStateError:
            pass
        else:
            preview["recovery"] = f"Inspect the pinned image recovery plan with tsw update {args.workflow_action} --recover --preview."
    return preview


async def run_simple_components(args: Namespace) -> None:
    try:
        result = await _run(args)
    except SelectionError as error:
        result = {"status": "invalid_selection", "diagnostics": [str(error)]}
    except (LifecycleStateError, UninstalledServiceError) as error:
        result = {"status": "blocked", "diagnostics": [str(error)]}
    except (ValueError, OSError):
        result = {"status": "blocked", "diagnostics": ["Cannot verify component state. Preserve the journal and inspect installation metadata."]}
    print(json.dumps(result, sort_keys=True, indent=None if args.json else 2))
    if result["status"] not in {"preview", "no_op", "completed", "recovered"}:
        raise SystemExit(2 if result["status"] in {"refused", "invalid_selection"} else 1)
