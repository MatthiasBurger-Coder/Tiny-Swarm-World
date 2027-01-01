"""Read-only product transition preview and interrupted-checkpoint admission."""
import asyncio
from dataclasses import dataclass

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError, ManifestSnapshot
from tiny_swarm_world.domain.lifecycle.product_upgrade import PRODUCT_UPGRADE_TARGETS, ProductCheckpoint, ProductPlan


@dataclass(frozen=True)
class ProductUpdatePreview:
    """Bind the operator's decision to exactly one inventory, checkpoint and reviewed plan."""
    target: str
    inventory: ManifestSnapshot
    checkpoint: ProductCheckpoint | None
    plan: ProductPlan | None
    report: dict[str, object]

    def require_unchanged(self, target, inventory, checkpoint, successors) -> None:
        if self.plan is None or self.plan.target.product.release != target:
            raise LifecycleStateError('This target has no executable preview.')
        if target not in PRODUCT_UPGRADE_TARGETS and self.plan.target != successors.execution(target):
            raise LifecycleStateError('The approved release identity changed. Repeat the preview.')
        if self.inventory != inventory or self.checkpoint != checkpoint:
            raise LifecycleStateError('Installation or checkpoint changed during approval. Repeat the preview.')


def _select_target(installation, inventory, checkpoint, requested, recovery):
    if checkpoint is not None:
        pinned = checkpoint.plan.target.product.release
        if requested is not None and requested != pinned:
            raise LifecycleStateError('Another product target owns the checkpoint. Preserve the original target.')
        return pinned
    if recovery:
        raise LifecycleStateError('No product checkpoint to recover.')
    if inventory.manifest is None or inventory.diagnostics:
        raise LifecycleStateError('A verified installation inventory is required. Inspect product version before updating.')
    candidates = installation.successors().candidates(inventory.manifest)
    if not candidates or (requested is not None and requested not in candidates):
        raise LifecycleStateError('No reviewed transition for this platform, installation and requested release.')
    if requested is None and len(candidates) != 1:
        raise LifecycleStateError('Choose a reviewed release with --to from: ' + ', '.join(candidates))
    return candidates[0] if requested is None else requested


async def prepare_product_update(service, requested: str | None, recovery: bool) -> ProductUpdatePreview:
    checkpoint = service.journal.load()
    inventory = service.manifests.load()
    target = _select_target(service.installation, inventory, checkpoint, requested, recovery)
    report, plan = await _preview(service.installation, checkpoint, target, recovery)
    if checkpoint is not None and target in PRODUCT_UPGRADE_TARGETS:
        await asyncio.to_thread(service.installation.validate, checkpoint.plan)
    if service.manifests.load() != inventory or service.journal.load() != checkpoint:
        raise LifecycleStateError('Installation changed while preparing the update. Repeat the preview.')
    report.update(availability_impact='Activation may interrupt management. No service image changes.',
                  backup='No automated data backup or restore. Preserve the installation and journal.',
                  installed=inventory.manifest.product.model_dump(mode='json') if inventory.manifest else None)
    if checkpoint is not None and checkpoint.stage == 'completed':
        report.update(status='verification_required', checkpoint='completed',
                      availability_impact='Verify the completed installation without activating it again.')
    return ProductUpdatePreview(target, inventory, checkpoint, plan, report)


async def preview_product_upgrade(installation, journal, target: str, *, recovery: bool = False) -> dict[str, object]:
    report, _ = await _preview(installation, journal.load(), target, recovery)
    return report


async def _preview(installation, checkpoint, target, recovery):
    successors = installation.successors()
    if target not in PRODUCT_UPGRADE_TARGETS and successors.preview(target) is None:
        raise LifecycleStateError('No reviewed product target. Preserve the installation and journal.')
    successor = successors.execution(target)
    if successor and checkpoint is not None:
        if checkpoint.plan.target != successor:
            raise LifecycleStateError('Another product target owns the checkpoint.')
        await asyncio.to_thread(installation.validate, checkpoint.plan)
    if successors.preview(target) is not None and successor is None:
        if recovery or checkpoint is not None:
            raise LifecycleStateError('Successor preview requires a direct installation without a product journal.')
        preview = await asyncio.to_thread(installation.preview_wsl_successor, target)
        result = {**preview, 'activation_allowed': False, 'preparation': 'prepared-git',
                  'recovery': 'Unavailable for this preview-only target. Preserve the original installation.'}
        if successors.host == 'wsl2':
            result['windows'] = 'Verify a compatible session helper and relay before activation. No Windows changes.'
        return result, None
    if recovery:
        if checkpoint is None or checkpoint.plan.target.product.release != target:
            raise LifecycleStateError('No matching product checkpoint; inspect the original target.')
        result = checkpoint.plan.preview()
        result['checkpoint'] = checkpoint.stage
        return result, checkpoint.plan
    if checkpoint is not None and checkpoint.stage != 'completed':
        raise LifecycleStateError('Product upgrade interrupted; preview --recover before resuming.')
    if checkpoint is not None and checkpoint.plan.target.product.release == target:
        result = checkpoint.plan.preview()
        result['status'] = 'verification_required'
        return result, checkpoint.plan
    plan = await asyncio.to_thread(installation.plan, target)
    return plan.preview(), plan
