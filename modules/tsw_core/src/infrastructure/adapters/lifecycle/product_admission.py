"""Read-only source admission, resource checks and pinned transition validation."""
import hashlib
import os
from pathlib import Path
import shutil
import sys
import tomllib

from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.domain.lifecycle.models import ProductIdentity
from tiny_swarm_world.domain.lifecycle.product_upgrade import (
    MIGRATIONS, NATIVE_SOURCE, PRODUCT_UPGRADE_TARGETS, RC6_MIGRATIONS, RC6_RELEASES, SOURCE_RELEASE, TARGET_RELEASE,
    ProductPlan, ProductRelease, WSL_BETA_SOURCE, admit_release_pair,
)
from tiny_swarm_world.infrastructure.adapters.lifecycle.release_policy import installation_successors, reviewed_successors
from tiny_swarm_world.infrastructure.adapters.lifecycle.desired_images import require_settled_updates
from tiny_swarm_world.infrastructure.adapters.lifecycle.manifest import decode_manifest
from tiny_swarm_world.infrastructure.adapters.lifecycle.product_layout import infra_root


def plan(installation, target):
    require_settled_updates(installation.root)
    _clean_source(installation, allow_external=True)
    if target not in PRODUCT_UPGRADE_TARGETS:
        from tiny_swarm_world.infrastructure.adapters.lifecycle.wsl_bundle import require_official_origin

        require_official_origin(installation)
    candidate = _build_plan(installation, target)
    installation.validate(candidate)
    return candidate


def preview_wsl_successor(installation, target):
    """Keep the bundle exception outside executable plans and recovery."""
    from tiny_swarm_world.infrastructure.adapters.lifecycle.wsl_bundle import preview_origin
    from tiny_swarm_world.infrastructure.adapters.lifecycle.wsl_successor import require_direct_source

    successors = installation.successors()
    successor = successors.preview(target)
    if successor is None:
        raise LifecycleStateError('No reviewed product successor.')
    require_settled_updates(installation.root)
    _clean_checkout(installation, allow_external=True)
    with preview_origin(installation, allow_bundle=successors.host == 'wsl2') as origin:
        candidate = _build_plan(installation, target)
        if candidate.target != successor or candidate.manifest.host != successors.host:
            raise LifecycleStateError('Product preview resolved a different release.')
        _validate_inputs(installation, candidate)
        require_settled_updates(installation.root)
        _clean_checkout(installation, allow_external=candidate.configuration_source is not None)
        snapshot = installation.manifests.load()
        require_direct_source(installation, snapshot, host=successors.host)
        if snapshot.token != candidate.manifest_token or snapshot.manifest != candidate.manifest:
            raise LifecycleStateError('Product source changed during preview.')
        return {**candidate.preview(), 'source_origin': origin}


def _build_plan(installation, target):
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_configuration_source import prepare, reserve_bytes

    binding = prepare(installation)
    snapshot = installation.manifests.load()
    if any(item.startswith('interrupted_write') for item in snapshot.diagnostics):
        raise LifecycleStateError('Interrupted manifest write requires review before product upgrade.')
    manifest = snapshot.manifest
    if target not in PRODUCT_UPGRADE_TARGETS:
        from tiny_swarm_world.infrastructure.adapters.lifecycle.wsl_successor import require_direct_source

        if manifest is None or installation_successors(manifest.host).preview(target) is None:
            raise LifecycleStateError('No reviewed successor for this installation platform.')
        require_direct_source(installation, snapshot, host=manifest.host)
    if target in RC6_RELEASES:
        active = installation.state / 'active'
        if active.exists() or active.is_symlink():
            raise LifecycleStateError('RC-6 requires a directly installed RC-5 checkout; retain existing managed activation.')
    if manifest is None:
        if installation.adoption_file is None:
            raise LifecycleStateError('Legacy installation needs an explicitly inventoried --adoption-manifest; no state inferred.')
        try:
            manifest = decode_manifest(Path(installation.adoption_file).read_bytes())
        except OSError:
            raise LifecycleStateError('Cannot read adoption manifest; supply a verified inventory without credential values.') from None
    installation.catalog.load().validate_manifest(manifest)
    source = installation._source_identity()
    recorded = manifest.product
    if target in RC6_RELEASES and recorded.release == '0.2.0':
        # Direct RC-5 installs recorded the Python package version as the release.
        recorded = recorded.model_copy(update={'release': TARGET_RELEASE})
    if recorded != source.product:
        raise LifecycleStateError('Installation inventory differs from actual source revision/lock/release; inspect explicit adoption.')
    target_release, changes = installation.source.resolve(target, host=manifest.host)
    admit_release_pair(source, target_release, installation_successors(manifest.host))
    plan = ProductPlan(source=source, target=target_release, manifest=manifest, manifest_token=snapshot.token,
                       adoption=snapshot.manifest is None, configuration_changes=changes,
                       migrations=RC6_MIGRATIONS if target in RC6_RELEASES else MIGRATIONS,
                       configuration_source=binding, resource_bytes=2147483648 + reserve_bytes(binding))
    return plan

def _source_identity(installation):
    try:
        revision = installation._command(('git', 'rev-parse', '--verify', 'HEAD'))
        package = tomllib.loads((installation.root / 'pyproject.toml').read_text())['project']['version']
        lock = 'sha256:' + hashlib.sha256((installation.root / 'requirements.lock').read_bytes()).hexdigest()
        for pinned in (NATIVE_SOURCE, WSL_BETA_SOURCE):
            if revision == pinned.product.revision:
                if package != pinned.package_version or lock != pinned.product.dependency_lock:
                    raise LifecycleStateError('Product source package or dependency lock differs from the pinned revision.')
                return pinned
        release = TARGET_RELEASE if revision == reviewed_successors().target_revision else SOURCE_RELEASE
        return ProductRelease(product=ProductIdentity(release=release, revision=revision, dependency_lock=lock),
                              package_version=package)
    except (OSError, ValueError, KeyError):
        raise LifecycleStateError('Source checkout identity cannot be verified.') from None

def _clean_source(installation, *, allow_external=False):
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_source import OFFICIAL_REPOSITORY

    _clean_checkout(installation, allow_external=allow_external)
    if installation._command(('git', 'remote', 'get-url', 'origin')) != OFFICIAL_REPOSITORY:
        raise LifecycleStateError('Source checkout must identify the official product repository without embedded credentials.')


def _clean_checkout(installation, *, allow_external):
    configured_infra = os.environ.get('TSW_INFRA_ROOT')
    if not allow_external and configured_infra and Path(configured_infra).expanduser().resolve() != infra_root(installation.root):
        raise LifecycleStateError('Product controller requires anchor infrastructure; unset TSW_INFRA_ROOT and inventory effective overrides before upgrading.')
    if installation._command(('git', '--no-optional-locks', 'status', '--porcelain', '--untracked-files=normal')):
        raise LifecycleStateError('Dirty checkout or unrelated untracked files; preserve operator work and commit or move it before upgrading.')
    if installation._command(('git', 'rev-parse', '--show-toplevel')) != str(installation.root):
        raise LifecycleStateError('Product anchor must be the actual prepared checkout root.')
    for name in ('.tiny-swarm-world', '.tiny-swarm-world/product', 'infra', 'modules', 'modules/tsw_core', 'modules/tsw_core/infra'):
        if (installation.root / name).is_symlink():
            raise LifecycleStateError('Product/state/configuration symlinks require manual review; no upgrade attempted.')
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_paths import require_private_product_paths

    require_private_product_paths(installation)

def validate(installation, plan):
    # Revalidate persisted reader metadata before source/runtime/staging effects.
    ProductPlan.model_validate(plan.model_dump())
    observed = None
    if plan.target.product.release not in PRODUCT_UPGRADE_TARGETS:
        from tiny_swarm_world.infrastructure.adapters.lifecycle.wsl_bundle import require_official_origin
        from tiny_swarm_world.infrastructure.adapters.lifecycle.wsl_successor import validate_transition

        admit_release_pair(plan.source, plan.target, installation_successors(plan.manifest.host))
        require_official_origin(installation)
        observed = installation.manifests.load()
        validate_transition(installation, plan, observed)
    elif plan.target.product.release in RC6_RELEASES or plan.source.product.revision in {
            NATIVE_SOURCE.product.revision, WSL_BETA_SOURCE.product.revision}:
        admit_release_pair(plan.source, plan.target, installation_successors(plan.manifest.host))
    require_settled_updates(installation.root)
    _clean_source(installation, allow_external=plan.configuration_source is not None)
    _validate_inputs(installation, plan, observed=observed)


def _validate_inputs(installation, plan, *, observed=None):
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_configuration_source import validate as validate_configuration

    validate_configuration(installation, plan)
    if installation._source_identity() != plan.source:
        raise LifecycleStateError('Source checkout changed since admission; preserve checkpoint and inspect drift.')
    resolved, changes = installation.source.resolve(plan.target.product.release, host=plan.manifest.host)
    if resolved != plan.target or changes != plan.configuration_changes:
        raise LifecycleStateError('Release ref/content moved; pinned operation cannot resume against a different target.')
    installation._host_and_resources(plan)
    snapshot = installation.manifests.load()
    if observed is not None and observed != snapshot:
        raise LifecycleStateError(f'{plan.manifest.host} manifest changed during transition validation.')
    expected = plan.committed_manifest()
    if not ((snapshot.token == plan.manifest_token and snapshot.manifest == (None if plan.adoption else plan.manifest))
            or snapshot.manifest == expected):
        raise LifecycleStateError('Installation state changed since product admission.')

def _host_and_resources(installation, plan):
    from tiny_swarm_world.infrastructure.adapters.host.host_environment_detector import HostEnvironmentDetector
    from tiny_swarm_world.domain.host_environment import HostEnvironmentKind

    detected = HostEnvironmentDetector().detect().environment
    if plan.target.product.release in RC6_RELEASES and plan.manifest.host != 'native-linux':
        raise LifecycleStateError('RC-6 upgrade requires a native Linux installation.')
    expected = {'native-linux': HostEnvironmentKind.NATIVE_LINUX, 'wsl2': HostEnvironmentKind.WSL2}[plan.manifest.host]
    if detected != expected or sys.version_info[:2] != (3, 12):
        raise LifecycleStateError('Product upgrade requires matching Linux/WSL2 inventory and Python 3.12.')
    if shutil.disk_usage(installation.root).free < plan.resource_bytes:
        raise LifecycleStateError('Product staging requires at least 2 GiB free space; old checkout/environment are retained.')
