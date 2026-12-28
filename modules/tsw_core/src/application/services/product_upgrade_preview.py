"""Read-only product transition preview and interrupted-checkpoint admission."""
import asyncio

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.domain.lifecycle.product_upgrade import executable_wsl_successor, wsl_successor


async def preview_product_upgrade(installation, journal, target: str, *, recovery: bool = False) -> dict[str, object]:
    checkpoint = journal.load()
    successor = executable_wsl_successor(target)
    if successor and checkpoint is not None:
        if checkpoint.plan.target != successor:
            raise LifecycleStateError('Another product target owns the checkpoint.')
        await asyncio.to_thread(installation.validate, checkpoint.plan)
    if wsl_successor(target) is not None and successor is None:
        if recovery or checkpoint is not None:
            raise LifecycleStateError('WSL successor preview requires a direct installation without a product journal.')
        preview = await asyncio.to_thread(installation.preview_wsl_successor, target)
        return {**preview, 'activation_allowed': False, 'preparation': 'prepared-git',
                'recovery': 'Unavailable for this preview-only target. Preserve the original installation.',
                'windows': 'Verify a compatible session helper and relay before activation. No Windows changes.'}
    if recovery:
        if checkpoint is None or checkpoint.plan.target.product.release != target:
            raise LifecycleStateError('No matching product checkpoint; inspect the original target.')
        result = checkpoint.plan.preview()
        result['checkpoint'] = checkpoint.stage
        return result
    if checkpoint is not None and checkpoint.stage != 'completed':
        raise LifecycleStateError('Product upgrade interrupted; preview --recover before resuming.')
    if checkpoint is not None and checkpoint.plan.target.product.release == target:
        result = checkpoint.plan.preview()
        result['status'] = 'verification_required'
        return result
    plan = await asyncio.to_thread(installation.plan, target)
    return plan.preview()
