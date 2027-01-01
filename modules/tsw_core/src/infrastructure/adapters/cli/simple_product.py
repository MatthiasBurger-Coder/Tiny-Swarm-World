"""Operator-facing product preview and approval for tsw update."""
from argparse import Namespace
import json
import sys

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.infrastructure import composition
from tiny_swarm_world.infrastructure.adapters.cli.consent import _live_consent_from_args


async def _request(args: Namespace, service):
    preview = await service.prepare_update(args.to, recovery=args.recover)
    if not args.live:
        return preview.report
    print(json.dumps(preview.report, sort_keys=True, indent=None if args.json else 2), file=sys.stderr, flush=True)
    if preview.plan is None:
        raise LifecycleStateError('This reviewed release allows preview only. Activation requires separate approval.')
    consent = _live_consent_from_args(args)
    if not consent.accepted:
        return {'status': 'refused', 'diagnostics': list(consent.missing_reasons)}
    return await service.run(preview.target, consent=consent, recovery=args.recover, approved=preview)


def _blocked(service, reason):
    result = {'status': 'blocked', 'diagnostics': [reason]}
    if service is None:
        return result
    try:
        checkpoint = service.journal.load()
    except (OSError, ValueError):
        return {**result, 'status': 'failed', 'recovery': 'Preserve the unreadable journal and inspect the original installation.'}
    if checkpoint is None:
        return result
    if checkpoint.stage == 'completed':
        return {**result, 'stage': checkpoint.stage,
                'recovery': 'Preserve the completed journal. Inspect the active release, inventory and runtime before retrying.'}
    return {**result, 'status': 'failed', 'stage': checkpoint.stage,
            'recovery': 'Preserve both checkouts and the journal. Run tsw update --recover --preview from the original management checkout.'}


async def run_simple_product(args: Namespace) -> None:
    service = None
    try:
        service = composition.build_product_upgrade()
        result = await _request(args, service)
    except LifecycleStateError as error:
        result = _blocked(service, str(error))
    except (OSError, ValueError):
        result = _blocked(service, 'Unable to verify the product release or installation. Preserve existing state.')
    print(json.dumps(result, sort_keys=True, indent=None if args.json else 2))
    if result['status'] not in {'preview', 'verification_required', 'completed', 'no_op'}:
        raise SystemExit(2 if result['status'] == 'refused' else 1)
