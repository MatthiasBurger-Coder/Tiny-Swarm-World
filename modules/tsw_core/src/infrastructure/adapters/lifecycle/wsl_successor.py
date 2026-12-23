"""Read-only WSL product provenance for a separately reviewed successor."""
from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.application.services.profile_completion import require_commit_candidate
from tiny_swarm_world.domain.lifecycle.product_upgrade import WSL_BETA_SOURCE, admit_release_pair, wsl_successor
from tiny_swarm_world.domain.lifecycle.profile_lifecycle import installation_manifest_sha256
from tiny_swarm_world.infrastructure.adapters.lifecycle.profile_change import JsonProfileChangeJournal
from tiny_swarm_world.infrastructure.adapters.lifecycle.profile_journal import JsonProfileLifecycleJournal


def require_original_commitment(root, manifest):
    creation = JsonProfileLifecycleJournal(root).load()
    if (manifest is None or manifest.host != 'wsl2' or manifest.schema_version != 2
            or manifest.product != WSL_BETA_SOURCE.product or manifest.installation_profile is None
            or creation is None or not creation.installation_committed or not creation.instance_uuid
            or creation.intent.profile.controller_revision != WSL_BETA_SOURCE.product.revision
            or JsonProfileChangeJournal(root).load() is not None
            or creation.installation_manifest_sha256 != installation_manifest_sha256(manifest)):
        raise LifecycleStateError('WSL successor requires the original committed schema-2 installation and profile.')
    require_commit_candidate(creation, manifest)
    return creation


def require_direct_source(installation, snapshot):
    from tiny_swarm_world.infrastructure.adapters.lifecycle.wsl_source_tree import verify_files

    journal = installation.state.parent / 'installation/product-upgrade.json'
    active = installation.state / 'active'
    if (not snapshot.token or snapshot.diagnostics or installation.adoption_file is not None
            or any(path.exists() or path.is_symlink() for path in (journal, active))):
        raise LifecycleStateError('WSL successor requires a direct installation without adoption or activation.')
    require_original_commitment(installation.root, snapshot.manifest)
    tree = installation._command(('git', '--no-replace-objects', 'rev-parse', '--verify', 'HEAD^{tree}'))
    if tree != 'bb74dd6a503369f6017196bf960da9bf234a5314':
        raise LifecycleStateError('WSL source tree differs from the reviewed checkout.')
    listing = installation._command(('git', '--no-replace-objects', 'ls-tree', '-r', '-z', '--full-tree', 'HEAD'))
    try:
        verify_files(installation.root, listing)
    except (OSError, RuntimeError, ValueError):
        raise LifecycleStateError('WSL working files differ from the reviewed source tree.') from None


def verify_session_transition(installation, checkpoint, snapshot):
    """Correlate retained creation and activation evidence without granting a session."""
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_paths import require_private_product_paths

    plan = checkpoint.plan
    revision = plan.target.product.revision
    if (checkpoint.stage != 'completed' or not plan.manifest_token or plan.adoption
            or plan.configuration_changes or plan.component_changes
            or wsl_successor(plan.target.product.release) != plan.target
            or snapshot.manifest != plan.committed_manifest() or snapshot.diagnostics):
        raise LifecycleStateError('WSL session has no matching completed product transition.')
    admit_release_pair(plan.source, plan.target)
    creation = require_original_commitment(installation.root, plan.manifest)
    require_private_product_paths(installation)
    state = installation.state
    activation = state / 'activations' / revision
    for link, destination in ((state / 'active', activation),
                              (activation / 'code', state / 'releases' / revision),
                              (activation / 'infra', state / 'infra' / revision)):
        if (not link.is_symlink() or link.readlink() != destination or not destination.is_dir()
                or destination.resolve(strict=True) != destination):
            raise LifecycleStateError('WSL product activation path drifted.')
    installation._verify_checkout(plan)
    installation.verify_active(plan)
    return creation
