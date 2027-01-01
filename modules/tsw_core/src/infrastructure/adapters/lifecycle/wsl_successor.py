"""Shared beta source provenance, activation invariants and WSL session checks."""
import os
import stat

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.application.services.profile_completion import require_commit_candidate
from tiny_swarm_world.domain.lifecycle.product_upgrade import (
    MIGRATIONS, admit_release_pair, successor_source,
)
from tiny_swarm_world.domain.lifecycle.profile_lifecycle import installation_manifest_sha256
from tiny_swarm_world.infrastructure.adapters.lifecycle.release_policy import installation_successors, reviewed_successors, wsl_successor
from tiny_swarm_world.infrastructure.adapters.lifecycle.product_journal import JsonProductJournal
from tiny_swarm_world.infrastructure.adapters.lifecycle.profile_change import JsonProfileChangeJournal
from tiny_swarm_world.infrastructure.adapters.lifecycle.profile_journal import JsonProfileLifecycleJournal


def require_original_commitment(root, manifest, *, host='wsl2'):
    source = successor_source(host).product
    creation = JsonProfileLifecycleJournal(root).load()
    if (manifest is None or manifest.host != host or manifest.schema_version != 2
            or manifest.product != source or manifest.installation_profile is None
            or creation is None or not creation.installation_committed or not creation.instance_uuid
            or creation.intent.profile.controller_revision != source.revision
            or creation.intent.profile.product_source_revision != source.revision
            or JsonProfileChangeJournal(root).load() is not None
            or creation.installation_manifest_sha256 != installation_manifest_sha256(manifest)):
        raise LifecycleStateError('Product successor requires the original committed schema-2 installation and profile.')
    require_commit_candidate(creation, manifest)
    return creation


def require_direct_source(installation, snapshot, *, host='wsl2'):
    journal = installation.state.parent / 'installation/product-upgrade.json'
    active = installation.state / 'active'
    if (not snapshot.token or snapshot.diagnostics or installation.adoption_file is not None
            or any(path.exists() or path.is_symlink() for path in (journal, active))):
        raise LifecycleStateError('Product successor requires a direct installation without adoption or activation.')
    require_original_commitment(installation.root, snapshot.manifest, host=host)
    _verify_source_tree(installation, host)


def _verify_source_tree(installation, host):
    from tiny_swarm_world.infrastructure.adapters.lifecycle.wsl_source_tree import verify_files

    tree = installation._command(('git', '--no-replace-objects', 'rev-parse', '--verify', 'HEAD^{tree}'))
    expected = {'wsl2': 'bb74dd6a503369f6017196bf960da9bf234a5314',
                'native-linux': 'ece63a47453c31e9278721e46b2b94c57d8d787e'}
    if tree != expected[host]:
        raise LifecycleStateError('Source tree differs from the reviewed checkout.')
    listing = installation._command(('git', '--no-replace-objects', 'ls-tree', '-r', '-z', '--full-tree', 'HEAD'))
    try:
        verify_files(installation.root, listing, host=host)
    except (OSError, RuntimeError, ValueError):
        raise LifecycleStateError('Working files differ from the reviewed source tree.') from None


def _load_checkpoint(installation):
    path = installation.state.parent / 'installation/product-upgrade.json'
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600 or path.resolve(strict=True) != path):
        raise LifecycleStateError('Unsafe product checkpoint.')
    checkpoint = JsonProductJournal(path).load()
    if checkpoint is None:
        raise LifecycleStateError('Product checkpoint disappeared.')
    return checkpoint


def validate_transition(installation, plan, snapshot):
    """The service holds the installation lease for mutation and recovery."""
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_configuration_source import reserve_bytes

    host = plan.manifest.host
    if (installation_successors(host).execution(plan.target.product.release) != plan.target
            or installation.adoption_file is not None or plan.adoption or not plan.manifest_token
            or plan.configuration_changes or plan.component_changes or plan.migrations != MIGRATIONS
            or plan.resource_bytes != 2147483648 + reserve_bytes(plan.configuration_source)
            or snapshot.diagnostics or not snapshot.token):
        raise LifecycleStateError('Product activation requires the reviewed executable plan.')
    checkpoint = _load_checkpoint(installation)
    if checkpoint is None:
        require_direct_source(installation, snapshot, host=host)
        return
    if checkpoint.plan != plan:
        raise LifecycleStateError('Product checkpoint belongs to a different plan.')
    require_original_commitment(installation.root, plan.manifest, host=host)
    _verify_source_tree(installation, host)
    _verify_progress(installation, checkpoint, snapshot)


def _verify_progress(installation, checkpoint, snapshot):
    plan, stage = checkpoint.plan, checkpoint.stage
    original = snapshot.manifest == plan.manifest and snapshot.token == plan.manifest_token
    committed = snapshot.manifest == plan.committed_manifest()
    if not ((original and stage != 'completed') or (committed and stage in {'committing', 'completed'})):
        raise LifecycleStateError('Manifest differs from the recorded upgrade stage.')

    active = installation.state / 'active'
    if active.is_symlink() or active.exists():
        if stage not in {'switching', 'switched', 'committing', 'completed'}:
            raise LifecycleStateError('Unexpected product activation before product switch.')
        _verify_activation(installation, plan)
    elif stage in {'switched', 'committing', 'completed'}:
        raise LifecycleStateError('Missing product activation.')


def verify_session_transition(installation, checkpoint, snapshot):
    """Correlate retained creation and activation evidence without granting a session."""
    plan = checkpoint.plan
    if (checkpoint.stage != 'completed' or not plan.manifest_token or plan.adoption
            or plan.configuration_changes or plan.component_changes
            or wsl_successor(plan.target.product.release) != plan.target
            or snapshot.manifest != plan.committed_manifest() or snapshot.diagnostics):
        raise LifecycleStateError('WSL session has no matching completed product transition.')
    admit_release_pair(plan.source, plan.target, reviewed_successors())
    creation = require_original_commitment(installation.root, plan.manifest)
    _verify_activation(installation, plan)
    return creation


def _verify_activation(installation, plan):
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_paths import require_private_product_paths

    revision = plan.target.product.revision
    require_private_product_paths(installation)
    state = installation.state
    activation = state / 'activations' / revision
    for link, destination in ((state / 'active', activation),
                              (activation / 'code', state / 'releases' / revision),
                              (activation / 'infra', state / 'infra' / revision)):
        if (not link.is_symlink() or link.readlink() != destination or not destination.is_dir()
                or destination.resolve(strict=True) != destination):
            raise LifecycleStateError('Product activation path drifted.')
    installation._verify_checkout(plan)
    installation.verify_active(plan)
