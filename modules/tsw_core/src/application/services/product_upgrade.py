"""Ordered, restartable product upgrades through existing lifecycle boundaries."""
import asyncio
from dataclasses import dataclass

from tiny_swarm_world.application.services.product_upgrade_preview import (
    ProductUpdatePreview, prepare_product_update, preview_product_upgrade,
)

from tiny_swarm_world.application.ports.lifecycle.installation_profile import InstallationLease, InstallationOperationLock, installation_operation
from tiny_swarm_world.application.ports.lifecycle import CatalogRepository, LifecycleStateError, ManifestRepository
from tiny_swarm_world.application.ports.lifecycle.product_upgrade import ProductInstallation, ProductRuntime, ProductUpgradeJournal
from tiny_swarm_world.domain.lifecycle.models import InstallationManifest
from tiny_swarm_world.domain.lifecycle.product_upgrade import (
    PRODUCT_UPGRADE_TARGETS, ProductCheckpoint, ProductPlan, Successors,
)
from tiny_swarm_world.domain.preflight import LiveConsent


from tiny_swarm_world.application.services.shared.settled_blocking import settled_blocking as _blocking


def _validate_checkpoint(checkpoint: ProductCheckpoint, target: str, successors: Successors) -> None:
    ProductCheckpoint.model_validate(checkpoint.model_dump())
    if checkpoint.plan.target.product.release != target:
        raise LifecycleStateError('Another product target owns the checkpoint.')
    if target not in PRODUCT_UPGRADE_TARGETS and checkpoint.plan.target != successors.execution(target):
        raise LifecycleStateError('Product checkpoint differs from the authorized target.')


class ProductUpgradeService:
    def __init__(self, manifests: ManifestRepository, installation: ProductInstallation,
                 journal: ProductUpgradeJournal, runtime: ProductRuntime, *,
                 operation_lock: InstallationOperationLock | None = None, operation_lease: InstallationLease | None = None,
                 profile_runtime_factory=None):
        self.manifests = manifests
        self.installation = installation
        self.journal = journal
        self.runtime = runtime
        self.operation_lock, self.operation_lease = operation_lock, operation_lease
        self.profile_runtime_factory = profile_runtime_factory

    async def check(self, catalog: CatalogRepository) -> dict[str, object]:
        """Resolve product previews and local component plans against one inventory."""
        from tiny_swarm_world.domain.lifecycle.update_planning import plan_component_updates

        snapshot = self.manifests.load()
        manifest = snapshot.manifest
        if manifest is None or snapshot.diagnostics:
            raise LifecycleStateError('A verified installation inventory is required for update discovery.')
        components = plan_component_updates(catalog.load(), manifest, manifest.resolved_services)
        product = await self._check_product(manifest)
        if self.manifests.load() != snapshot:
            raise LifecycleStateError('Installation inventory changed during discovery. Repeat the check.')
        return {'installed': manifest.product.model_dump(mode='json'), 'host': manifest.host,
                'product': product, 'components': components.model_dump(mode='json'),
                'component_source': 'local catalog and recorded inventory only'}

    async def _check_product(self, manifest: InstallationManifest) -> dict[str, object]:
        try:
            candidates = self.installation.successors().candidates(manifest)
        except LifecycleStateError as error:
            return {'status': 'unverified', 'reason': str(error)}
        if not candidates:
            return {'status': 'unsupported', 'reason': 'No reviewed transition for this platform and installed identity.'}
        results: list[dict[str, object]] = []
        for tag in candidates:
            try:
                preview = await self.preview(tag)
            except LifecycleStateError as error:
                results.append({'target': tag, 'status': 'unverified', 'reason': str(error)})
            except (OSError, ValueError):
                results.append({'target': tag, 'status': 'unverified',
                                'reason': 'Unable to verify the source, target or installation.'})
            else:
                results.append({'target': tag, 'status': preview['status'], 'preview': preview,
                                'availability_impact': 'Activation may interrupt management. No service image changes.',
                                'backup': 'No automated data backup or restore. Preserve the installation and journal.'})
        status = 'unverified' if any(item['status'] != 'preview' for item in results) else 'preview'
        return {'status': status, 'targets': results}

    async def preview(self, target: str, *, recovery: bool = False) -> dict[str, object]:
        return await preview_product_upgrade(self.installation, self.journal, target, recovery=recovery)

    async def prepare_update(self, target: str | None, *, recovery: bool = False) -> ProductUpdatePreview:
        return await prepare_product_update(self, target, recovery)

    async def run(self, target: str, *, consent: LiveConsent, recovery: bool = False,
                  approved: ProductUpdatePreview | None = None) -> dict[str, object]:
        if not consent.accepted:
            return {'status': 'refused', 'diagnostics': list(consent.missing_reasons)}
        successors = self.installation.successors()
        if target not in PRODUCT_UPGRADE_TARGETS and successors.execution(target) is None:
            raise LifecycleStateError(f"Unsupported product release or downgrade; use {', '.join(PRODUCT_UPGRADE_TARGETS)}.")
        with installation_operation(self.operation_lock, 'product-upgrade', self.operation_lease) as lease, lease.journal('product'), self.journal.exclusive():
            from tiny_swarm_world.application.services.runtime_policy import admit_runtime_policy

            inventory = self.manifests.load()
            checkpoint = self.journal.load()
            if approved is not None:
                approved.require_unchanged(target, inventory, checkpoint, successors)
            execution = _ProductExecution(self.manifests, self.installation, self.journal, self.runtime)
            installed = inventory.manifest
            profile_operation = None if installed is None else await admit_runtime_policy(
                installed, lease, 'recovery' if recovery else 'product-upgrade', consent, self.profile_runtime_factory)
            if checkpoint is not None:
                _validate_checkpoint(checkpoint, target, successors)
            if checkpoint is not None and checkpoint.stage == 'completed':
                await execution.verify_completed(checkpoint)
                return {'status': 'no_op', 'product': checkpoint.plan.target.product.model_dump(mode='json'),
                        'resolved_services': list(checkpoint.plan.manifest.resolved_services)}
            if checkpoint is None:
                if recovery:
                    raise LifecycleStateError('No product checkpoint to recover.')
                # Revalidate the exact plan including its private, in-memory configuration binding.
                plan = approved.plan if approved is not None else await asyncio.to_thread(self.installation.plan, target)
                if plan is None:
                    raise LifecycleStateError('Preview-only release cannot be activated.')
                ProductPlan.model_validate(plan.model_dump())
                await _blocking(self.installation.validate, plan)
                identities = await self.runtime.verify(plan.manifest, plan=plan)
                checkpoint = ProductCheckpoint(plan=plan, stage='admitted', service_identities=identities)
                self.journal.save(checkpoint)
            elif not recovery:
                raise LifecycleStateError('Interrupted upgrade requires explicit --recover with the original target.')
            return await execution.execute(checkpoint, profile_operation)


@dataclass(frozen=True)
class _ProductExecution:
    manifests: ManifestRepository
    installation: ProductInstallation
    journal: ProductUpgradeJournal
    runtime: ProductRuntime

    async def execute(self, checkpoint: ProductCheckpoint, profile_operation=None) -> dict[str, object]:
        from tiny_swarm_world.application.services.runtime_policy import recheck_runtime_policy

        await recheck_runtime_policy(profile_operation)
        plan = checkpoint.plan
        await _blocking(self.installation.validate, plan)
        stages = ('admitted', 'staging', 'staged', 'migrating', 'migrated', 'verifying', 'verified',
                  'switching', 'switched', 'committing', 'completed')
        index = stages.index(checkpoint.stage)
        if index <= 1:
            checkpoint = self._save(checkpoint, 'staging')
            await recheck_runtime_policy(profile_operation)
            await _blocking(self.installation.stage, plan)
            checkpoint = self._save(checkpoint, 'staged')
        if index <= 3:
            checkpoint = self._save(checkpoint, 'migrating')
            await recheck_runtime_policy(profile_operation)
            await _blocking(self.installation.migrate, plan)
            checkpoint = self._save(checkpoint, 'migrated')
        # Verification is always fresh, including after an interrupted switch/commit.
        # A retry must retain proof of a possible switch or manifest commit.
        resumed_switch = index >= stages.index('switching')
        if not resumed_switch:
            checkpoint = self._save(checkpoint, 'verifying')
        await _blocking(self.installation.verify_product, plan)
        await _blocking(self.installation.verify_target_runtime, plan)
        identities = await self.runtime.verify(plan.manifest, plan=plan)
        if identities != checkpoint.service_identities:
            raise LifecycleStateError('Installed service identities changed; preserve checkpoint and inspect runtime drift.')
        if not resumed_switch:
            checkpoint = self._save(checkpoint, 'verified')
            checkpoint = self._save(checkpoint, 'switching')
        if checkpoint.stage == 'switching':
            await recheck_runtime_policy(profile_operation)
            if resumed_switch and await _blocking(self.installation.activation_present):
                await _blocking(self.installation.verify_active, plan)
            else:
                await _blocking(self.installation.activate, plan)
            checkpoint = self._save(checkpoint, 'switched')
        else:
            await _blocking(self.installation.verify_active, plan)
        if checkpoint.stage != 'committing':
            checkpoint = self._save(checkpoint, 'committing')
        await recheck_runtime_policy(profile_operation)
        self._commit(plan)
        self._save(checkpoint, 'completed')
        return {'status': 'completed', 'product': plan.target.product.model_dump(mode='json'),
                'resolved_services': list(plan.manifest.resolved_services),
                'recovery': 'previous checkout/environment retained; downgrade/data restore unsupported'}

    def _save(self, checkpoint, stage):
        updated = checkpoint.model_copy(update={'stage': stage})
        self.journal.save(updated)
        return updated

    def _commit(self, plan: ProductPlan) -> None:
        snapshot = self.manifests.load()
        desired = plan.committed_manifest()
        if snapshot.manifest == desired:
            return
        if snapshot.token != plan.manifest_token or (snapshot.manifest is not None and snapshot.manifest != plan.manifest):
            raise LifecycleStateError('Installation state changed; preserve product checkpoint and inspect drift.')
        self.manifests.save(desired, expected_token=plan.manifest_token)

    async def verify_completed(self, checkpoint: ProductCheckpoint) -> None:
        plan = checkpoint.plan
        snapshot = self.manifests.load()
        if snapshot.manifest != plan.committed_manifest():
            raise LifecycleStateError('Completed product state drifted; inspect manifest before retrying.')
        await asyncio.to_thread(self.installation.validate, plan)
        await asyncio.to_thread(self.installation.verify_product, plan)
        await asyncio.to_thread(self.installation.verify_target_runtime, plan)
        await asyncio.to_thread(self.installation.verify_active, plan)
        if await self.runtime.verify(snapshot.manifest, plan=plan) != checkpoint.service_identities:
            raise LifecycleStateError('Completed product runtime drifted; no-op cannot be verified.')
