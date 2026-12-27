"""Explicit product target, read-only preview and existing live consent transport."""
from argparse import ArgumentParser, Namespace
import json

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.domain.lifecycle.product_upgrade import PRODUCT_UPGRADE_TARGETS, executable_wsl_successor, wsl_successor
from tiny_swarm_world.infrastructure import composition


def validate_product_args(parser: ArgumentParser, args: Namespace):
    args.product_upgrade_command = (args.workflow_namespace, args.workflow_action) == ('product', 'upgrade')
    if not args.product_upgrade_command:
        if args.adoption_manifest is not None:
            parser.error('--adoption-manifest requires product upgrade')
        return
    if wsl_successor(args.to) is not None:
        if args.adoption_manifest or args.preview == args.live:
            parser.error('WSL successor requires exactly one of --preview or --live and no adoption.')
        if (args.live or args.recover) and executable_wsl_successor(args.to) is None:
            parser.error('Reviewed WSL successor permits initial preview only. Activation requires separate approval.')
    elif args.to not in PRODUCT_UPGRADE_TARGETS or args.preview == args.live:
        parser.error(f"product upgrade requires --to {' or '.join(PRODUCT_UPGRADE_TARGETS)} and exactly one of --preview or --live")
    if (args.preview and args.approve_live) or args.confirm or args.preflight or args.service_profile_explicit:
        parser.error('product upgrade cannot combine preview/approval, confirmation, preflight or preset overrides')
    if args.services or args.minimal or args.selection_config or args.runtime or args.apply or args.incus or args.linux_forwarding:
        parser.error('product upgrade uses the complete installed selection and cannot use selection/network options')
    if any(item is not None for item in (args.stack, args.service, args.from_image, args.to_image, args.lxc_backend)):
        parser.error('product upgrade uses the recorded Classic runtime, not platform/component overrides')
    if args.recover and args.adoption_manifest:
        parser.error('product recovery uses its pinned inventory; omit --adoption-manifest')


async def run_product_upgrade(args):
    from tiny_swarm_world.infrastructure.adapters.cli.consent import _live_consent_from_args

    service = None
    try:
        consent = None if args.preview else _live_consent_from_args(args)
        if consent is not None and not consent.accepted:
            result = {'status': 'refused', 'diagnostics': list(consent.missing_reasons)}
        else:
            service = composition.build_product_upgrade(adoption_file=args.adoption_manifest)
            result = await _run_request(args, service, consent)
    except (ValueError, OSError) as error:
        if executable_wsl_successor(args.to) is not None:
            result = {'status': 'failed' if isinstance(error, OSError) else 'blocked',
                      'diagnostics': ['WSL upgrade unavailable. Preserve both checkouts and inspect the pinned checkpoint.']}
        elif wsl_successor(args.to) is not None:
            result = {'status': 'failed' if isinstance(error, OSError) else 'blocked',
                      'activation_allowed': False,
                      'diagnostics': ['WSL preview unavailable. Preserve the original installation and journal. '
                                      'Check source, published target, profile, storage and host requirements.']}
        elif isinstance(error, LifecycleStateError):
            result = _failure_result(service, error, args.to)
        elif isinstance(error, OSError):
            result = {'status': 'failed', 'diagnostics': ['Product storage unavailable; preserve staged state and inspect recovery.']}
        else:
            result = {'status': 'blocked', 'diagnostics': ['Product operation blocked; preserve source and checkpoint. Inspect release, inventory, host/resources and --recover --preview.']}
    print(json.dumps(result, sort_keys=True, indent=None if args.json else 2))
    if result['status'] not in {'preview', 'verification_required', 'completed', 'no_op'}:
        raise SystemExit(2 if result['status'] == 'refused' else 1)


async def _run_request(args, service, consent):
    if args.preview:
        return await service.preview(args.to, recovery=args.recover)
    if args.to == "beta-1-wsl13-rc11":
        if not consent.accepted or not args.live or args.approve_live:
            raise ValueError("Explicit RC11 upgrade consent required")
        with composition.confirmed_rc11_runtime():
            return await service.run(args.to, consent=consent, recovery=args.recover)
    return await service.run(args.to, consent=consent, recovery=args.recover)


def _failure_result(service, error, target):
    result = {'status': 'blocked', 'diagnostics': [str(error)],
              'recovery': f'preserve source/checkpoint; use product upgrade --to {target} --recover --preview from management checkout'}
    if service is None:
        return result
    try:
        checkpoint = service.journal.load()
        if checkpoint is not None and checkpoint.stage != 'completed':
            result.update(status='failed', stage=checkpoint.stage)
    except LifecycleStateError:
        result.update(status='failed', stage='unknown; checkpoint unavailable')
    return result
