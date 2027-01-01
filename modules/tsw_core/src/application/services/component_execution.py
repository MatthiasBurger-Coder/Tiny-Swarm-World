"""Sequential selected-batch coordination around the existing Classic executor."""
from dataclasses import dataclass

from tiny_swarm_world.application.ports.lifecycle.installation_profile import InstallationLease, InstallationOperationLock, installation_operation, require_legacy_runtime_policy
from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError, ManifestRepository
from tiny_swarm_world.application.ports.lifecycle.component_execution import ComponentRuntime, UpdateJournal
from tiny_swarm_world.application.services.component_updates import ApplicationSelection, ComponentUpdateService
from tiny_swarm_world.domain.lifecycle.models import ConfigurationReference, comparable_manifest, migrate_manifest_v1
from tiny_swarm_world.domain.lifecycle.update_execution import UpdateBatch, UpdateStage
from tiny_swarm_world.domain.lifecycle.update_planning import plan_component_updates
from tiny_swarm_world.domain.preflight import LiveConsent


@dataclass(frozen=True)
class ComponentReview:
    selection: ApplicationSelection
    previous: UpdateBatch | None
    token: str | None
    recovery: bool


def _check_forward_policy(planning: ComponentUpdateService, batch: UpdateBatch) -> None:
    target_id = None
    if len(batch.plan.services) == 1 and batch.plan.services[0].target is not None:
        target_id = batch.plan.services[0].target.target_id
    plan = plan_component_updates(planning.catalog.load(), batch.original, batch.plan.requested_services, target_id)
    if plan.model_copy(update={"manifest_token": batch.plan.manifest_token}) != batch.plan:
        raise LifecycleStateError("Forward resume is blocked because the current catalog no longer qualifies this target.")


def review_component_update(planning: ComponentUpdateService, journal: UpdateJournal,
                            name: str | None, target_id: str | None, *, recovery: bool) -> ComponentReview:
    """Bind consent to one inventory and the original journal, including partial --all batches."""
    previous = journal.load()
    if not recovery and (previous is None or previous.settled):
        selection = planning.select_applications(name, target_id)
        return ComponentReview(selection, previous, selection.plan.manifest_token, False)
    if previous is None or (name is not None and previous.plan.requested_services != (name,)):
        raise LifecycleStateError("Resume or recovery requires the original component selection and checkpoint.")
    if previous.direction == "recover" and (not recovery or previous.settled):
        raise LifecycleStateError("Inspect the existing recovery checkpoint before requesting a new transition.")
    if target_id and (recovery or any(not item.target or item.target.target_id != target_id
                                     for item in previous.plan.services)):
        raise LifecycleStateError("The target differs from the original component checkpoint.")
    snapshot = planning.manifests.load()
    if snapshot.manifest is None or snapshot.diagnostics:
        raise LifecycleStateError("Valid installation state required before resuming.")
    _validate_manifest(previous, snapshot.manifest)
    if any(item.backup_required or item.migrations or item.lifecycle_owner != "stack-update"
           for item in previous.plan.services):
        raise LifecycleStateError("The checkpoint requires dedicated backup or migration support.")
    if any(not version.image_digest or not version.image_repository for stage in previous.stages
           for version in (stage.source, stage.target)):
        raise LifecycleStateError("Recovery requires verified original image pins.")
    if not recovery:
        _check_forward_policy(planning, previous)
    return ComponentReview(ApplicationSelection(previous.plan, ()), previous, snapshot.token, recovery)


class ComponentUpdateExecution:
    def __init__(self, planning: ComponentUpdateService, manifests: ManifestRepository,
                 journal: UpdateJournal, runtime: ComponentRuntime, *,
                 operation_lock: InstallationOperationLock | None = None, operation_lease: InstallationLease | None = None):
        self.planning, self.manifests = planning, manifests
        self.journal, self.runtime = journal, runtime
        self.operation_lock, self.operation_lease = operation_lock, operation_lease

    async def run(self, requested: tuple[str, ...], target_id: str | None = None, *,
                  consent: LiveConsent | None, recovery: bool = False,
                  review: ComponentReview | None = None) -> dict[str, object]:
        if consent is None or not consent.accepted:
            return {'status': 'refused', 'diagnostics': ['Explicit live consent required.']}
        with installation_operation(self.operation_lock, 'component-update', self.operation_lease) as lease, lease.journal('component'), self.journal.exclusive():
            from copy import copy

            execution = copy(self)
            execution.runtime = self.runtime.for_operation(lease)
            admission = getattr(execution.runtime, 'admit_runtime', None)
            if callable(admission):
                await admission(consent, recovery=recovery)
            batch = execution._admit(requested, target_id, recovery, review)
            execution.runtime.validate(batch.stages)
            batch = batch.model_copy(update={'direction': 'recover' if recovery else 'apply'})
            if review is not None and not recovery and batch.plan.status == "no_op":
                for stage in batch.stages:
                    if not await execution.runtime.transition(stage, consent, recovery=False):
                        raise LifecycleStateError("Live verification failed. Inspect runtime drift before updating.")
                return {"status": "no_op", "stages": []}
            self.journal.save(batch)
            return await _execute(execution, batch, consent, recovery)

    def _admit(self, requested: tuple[str, ...], target_id: str | None, recovery: bool,
               review: ComponentReview | None = None) -> UpdateBatch:
        snapshot = self.manifests.load()
        previous = self.journal.load()
        if snapshot.manifest is None or snapshot.diagnostics:
            raise LifecycleStateError('Valid installation state required before execution.')
        admit_policy = getattr(self.runtime, 'validate_manifest', None)
        if callable(admit_policy):
            admit_policy(snapshot.manifest)
        else:
            require_legacy_runtime_policy(snapshot.manifest)
        if review is not None:
            if (previous != review.previous or review.recovery != recovery or snapshot.token != review.token
                    or tuple(sorted(requested)) != review.selection.plan.requested_services):
                raise LifecycleStateError("Component inventory or checkpoint changed after preview. Preview again.")
            if previous is not None and previous.settled and not recovery:
                previous = None
        if previous is not None:
            matching = (tuple(sorted(requested)) == previous.plan.requested_services
                        and (target_id is None or all(item.target and item.target.target_id == target_id
                                                     for item in previous.plan.services)))
            terminal = previous.settled
            if matching:
                if previous.original.installation_id != snapshot.manifest.installation_id:
                    raise LifecycleStateError('Update journal belongs to another installation.')
                if previous.direction == 'recover' and not recovery:
                    raise LifecycleStateError('This transition was recovered; inspect and preview a new transition explicitly.')
                _validate_manifest(previous, snapshot.manifest)
                if not recovery:
                    _check_forward_policy(self.planning, previous)
                return previous
            if not terminal or recovery:
                raise LifecycleStateError('Another transition requires resume/recovery with its original service selection.')
        if recovery:
            raise LifecycleStateError('No original component transition is available for recovery.')
        plan = self.planning.preview(requested, target_id)
        if review is not None and plan != review.selection.plan:
            raise LifecycleStateError("Component policy changed after preview. Preview again.")
        if plan.status == 'blocked' or plan.manifest_token != snapshot.token:
            raise LifecycleStateError('Update plan blocked or stale; inspect supported targets and preview again.')
        if any((item.backup_required or item.migrations) and item.status != "no_op" for item in plan.services):
            raise LifecycleStateError('Backup/migration execution is unqualified; no mutation started. Image rollback is not data restore.')
        stages = tuple(UpdateStage(service_id=item.service_id, component_id=change.component_id,
                                   source=change.desired, target=change.target)
                       for item in plan.services for change in item.components if change.target is not None)
        return UpdateBatch(original=snapshot.manifest, plan=plan, stages=stages,
                           profile_intent=getattr(self.runtime, 'profile_intent', None))


def _validate_manifest(batch, current):
    # Only this batch's verified component fields and managed pin references may differ.
    allowed = {stage.component_id: (stage.source, stage.target) for stage in batch.stages}
    original = {item.component_id: item for item in batch.original.components}
    for item in current.components:
        prior = original.get(item.component_id)
        if prior is None or item.service_id != prior.service_id or (item.component_id not in allowed and item != prior):
            raise LifecycleStateError('Installation changed outside this update; inspect before resuming.')
        if item.component_id in allowed and item.desired not in allowed[item.component_id]:
            raise LifecycleStateError('Desired image conflicts with the original transition.')
    if len(current.components) != len(batch.original.components):
        raise LifecycleStateError('Installation component inventory changed.')
    managed_keys = {'component-update.' + name for name in allowed}
    retained = tuple(item for item in current.configuration_references if item.key not in managed_keys)
    original_refs = tuple(item for item in batch.original.configuration_references if item.key not in managed_keys)
    if retained != original_refs:
        raise LifecycleStateError('Unrelated configuration changed during update.')
    old_owners = batch.original.effective_stack_ownership()
    new_owners = current.effective_stack_ownership()
    if set(old_owners) != set(new_owners) or any(
            new_owners[name] not in (old, batch.verified_stack_ownership.get(name))
            for name, old in old_owners.items()):
        raise LifecycleStateError('Unrelated stack management ownership changed during update.')
    ignored = {'components', 'configuration_references', 'stack_ownership'}
    if {key: value for key, value in comparable_manifest(current).items() if key not in ignored} != {key: value for key, value in comparable_manifest(batch.original).items() if key not in ignored}:
        raise LifecycleStateError('Installation selection or credentials changed; inspect before resuming.')


async def _execute(execution, batch, consent, recovery):
    indexes = range(len(batch.stages) - 1, -1, -1) if recovery else range(len(batch.stages))
    for index in indexes:
        stage = batch.stages[index]
        batch = _record(execution, batch, index, 'recovering' if recovery else 'applying')
        if not await execution.runtime.transition(stage, consent, recovery=recovery):
            batch = _record(execution, batch, index, 'failed')
            status = 'partial' if any(s.outcome in {'committed', 'recovered'} for s in batch.stages) else 'failed'
            return _result(batch, status)
        batch = _record(execution, batch, index, 'runtime_verified')
        _commit(execution, batch, stage, recovery)
        batch = _record(execution, batch, index, 'recovered' if recovery else 'committed')
    return _result(batch, 'recovered' if recovery else 'completed')


def _record(execution, batch, index, outcome):
    stages = list(batch.stages)
    stages[index] = stages[index].model_copy(update={'outcome': outcome})
    owners = dict(batch.verified_stack_ownership)
    if outcome == 'runtime_verified':
        verified = getattr(execution.runtime, 'verified_stack_ownership', {})
        owners.update(verified)
    updated = batch.model_copy(update={'stages': tuple(stages), 'verified_stack_ownership': owners})
    execution.journal.save(updated)
    return updated


def _commit(execution, batch, stage, recovery):
    snapshot = execution.manifests.load()
    if snapshot.manifest is None or snapshot.diagnostics:
        raise LifecycleStateError('Runtime verified but configuration commit unavailable; resume the original operation.')
    _validate_manifest(batch, snapshot.manifest)
    service_plan = next(item for item in batch.plan.services if item.service_id == stage.service_id)
    if service_plan.status == 'no_op':
        # Live revalidation settles the journal without rewriting admitted state.
        return
    version = stage.source if recovery else stage.target
    components = tuple(item.model_copy(update={'desired': version, 'observed': version})
                       if item.component_id == stage.component_id else item for item in snapshot.manifest.components)
    references = tuple(item for item in snapshot.manifest.configuration_references
                       if item.key != 'component-update.' + stage.component_id)
    reference = ConfigurationReference(key='component-update.' + stage.component_id,
                                       source='managed_default', reference=stage.component_id)
    migrated = migrate_manifest_v1(snapshot.manifest)
    owners = migrated.effective_stack_ownership()
    if stage.service_id in batch.verified_stack_ownership:
        owners[stage.service_id] = batch.verified_stack_ownership[stage.service_id]
    updated = migrated.model_copy(update={'components': components, 'configuration_references': (*references, reference),
                                          'stack_ownership': owners})
    execution.manifests.save(updated, expected_token=snapshot.token)


def _result(batch, status):
    return {'status': status, 'direction': batch.direction,
            'stages': [{'service_id': s.service_id, 'component_id': s.component_id, 'outcome': s.outcome}
                       for s in batch.stages], 'recovery_limit': 'Image rollback is not persistent-data restore.'}


def component_recovery_preview(journal: UpdateJournal, requested: tuple[str, ...]) -> dict[str, object]:
    """Describe the original reverse image transition without runtime initialization."""
    batch = journal.load()
    if batch is None or tuple(sorted(requested)) != batch.plan.requested_services:
        raise LifecycleStateError('Recovery requires the original recorded service selection.')
    return {'status': 'preview', 'direction': 'recover', 'execution': 'not performed (read-only preview)',
            'stages': [{'service_id': stage.service_id, 'component_id': stage.component_id,
                        'from': stage.target.model_dump(mode='json'), 'to': stage.source.model_dump(mode='json'),
                        'outcome': stage.outcome} for stage in reversed(batch.stages)],
            'recovery_limit': 'Image rollback is not persistent-data restore.'}
