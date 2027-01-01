"""Opt-in disposable WSL qualification. Never accepts an installation path."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import venv

SOURCE = '1780746861b9e09ed3abf4717ee63229a1819a15'
TARGET = '9d1de0ae3213804aefcc7bb6321134643ddf5c6f'
TREES = {SOURCE: 'bb74dd6a503369f6017196bf960da9bf234a5314',
         TARGET: '167aeabe71bdb6f3344889596fb17129a0c63f31'}
VERSION = '0.6.3'


def git(root, *args):
    return subprocess.run(['git', '-C', root, *args], check=True, capture_output=True,
                          text=True, timeout=60).stdout.strip()


def check_tree(root, revision):
    if (git(root, 'rev-parse', 'HEAD') != revision or git(root, 'rev-parse', 'HEAD^{tree}') != TREES[revision]
            or git(root, 'status', '--porcelain')):
        raise RuntimeError('Unexpected checkout or local changes')


def checkout(bare, root, revision):
    git(bare, 'clone', '--quiet', '--no-hardlinks', '--no-checkout', str(bare), str(root))
    git(root, 'checkout', '--quiet', '--detach', revision)
    check_tree(root, revision)


class StopAfterSave(Exception):
    pass


async def scenario(root, bare, dependencies, stop):
    from ruamel.yaml import YAML
    from modules.tsw_core.tests.domain.lifecycle.test_models import manifest_fixture
    from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
    from tiny_swarm_world.application.services.product_upgrade import ProductUpgradeService
    from tiny_swarm_world.domain.host_environment import HostEnvironmentKind
    from tiny_swarm_world.domain.lifecycle.models import ProductIdentity, migrate_manifest_v1
    from tiny_swarm_world.domain.lifecycle.product_upgrade import ProductPlan, ProductRelease, admit_release_pair
    from tiny_swarm_world.domain.preflight import LiveConsent
    from tiny_swarm_world.infrastructure.adapters.host.host_environment_detector import HostEnvironmentDetector
    from tiny_swarm_world.infrastructure.adapters.lifecycle.catalog import NativeComponentCatalog
    from tiny_swarm_world.infrastructure.adapters.lifecycle.installation_operation_lock import JsonInstallationOperationLock
    from tiny_swarm_world.infrastructure.adapters.lifecycle.manifest import JsonManifestRepository
    from tiny_swarm_world.infrastructure.adapters.lifecycle import product_configuration_source as binding
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_configuration_validation import PROVIDER
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_installation import PreparedProductInstallation
    from tiny_swarm_world.infrastructure.adapters.lifecycle.product_journal import JsonProductJournal
    from tiny_swarm_world.infrastructure.process.runner import SubprocessProcessRunner

    checkout(bare, root, SOURCE)
    lock = 'sha256:' + hashlib.sha256((root / 'requirements.lock').read_bytes()).hexdigest()

    def release(revision):
        product = ProductIdentity(release=VERSION, revision=revision, dependency_lock=lock)
        return ProductRelease(product=product, package_version=VERSION, supported_manifest_schemas=(1, 2))

    from tiny_swarm_world.infrastructure.adapters.lifecycle.release_policy import reviewed_successors

    source, target = release(SOURCE), release(TARGET)
    successors = reviewed_successors()
    try:
        admit_release_pair(source, target, successors)
    except ValueError:
        pass
    else:
        raise AssertionError('Reassess fixture after production admission changes')

    state = root / '.tiny-swarm-world'
    directory = state / 'installation'
    directory.mkdir(parents=True)
    manifests = JsonManifestRepository(directory / 'manifest.json')
    fixture = manifest_fixture()
    catalog = NativeComponentCatalog(root).load()
    services = tuple(service.service_id for service in catalog.services)
    components = tuple(item for service in catalog.services for item in service.components)
    manifest = migrate_manifest_v1(fixture.model_copy(update={
        'service_preset': 'service-access', 'requested_services': services, 'resolved_services': services,
        'host': 'wsl2', 'product': source.product, 'components': components}))
    catalog.validate_manifest(manifest)
    original = manifests.save(manifest, expected_token=None)
    marker = state / 'fixture-data'
    marker.write_bytes(os.urandom(32))
    data = marker.read_bytes()
    external = root.parent / 'effective'
    shutil.copytree(root / 'modules/tsw_core/infra', external)
    external.chmod(0o700)
    override = external / PROVIDER
    yaml = YAML()
    config = yaml.load(override)
    for node in config['nodes']:
        node['resources']['memory'] = '2GiB'
    yaml.dump(config, override)
    changed = override.read_bytes()
    assert changed != (root / 'modules/tsw_core/infra' / PROVIDER).read_bytes()
    os.environ['TSW_INFRA_ROOT'] = str(external)
    journal_path = directory / 'product-upgrade.json'
    active = state / 'product/active'

    class FixtureInstallation(PreparedProductInstallation):
        def _host_and_resources(self, plan):
            # RC-6 production admission is native-only. This fixture requires WSL2.
            assert plan == expected and plan.manifest.host == 'wsl2'
            assert HostEnvironmentDetector().detect().environment == HostEnvironmentKind.WSL2
            assert shutil.disk_usage(root).free >= plan.resource_bytes

        def plan(self, target):
            assert target == VERSION
            return expected

        def validate(self, plan):
            self._host_and_resources(plan)
            check_tree(root, SOURCE)
            assert manifests.load().manifest in (manifest, expected.committed_manifest())
            binding.validate(self, plan)

        def stage(self, plan):
            binding.capture_source(self, plan)
            destination = self.directory(plan)
            destination.parent.mkdir(parents=True)
            checkout(bare, destination, TARGET)
            env = destination / '.venv'
            venv.EnvBuilder(with_pip=True, symlinks=True).create(env)
            shutil.copytree(dependencies, env / 'lib/python3.12/site-packages', dirs_exist_ok=True)

        def verify_target_runtime(self, plan):
            check_tree(self.directory(plan), TARGET)
            assert marker.read_bytes() == data

    class FixtureRuntime:
        async def verify(self, current, *, plan):
            assert current.resolved_services == manifest.resolved_services
            return {key: 'fixture-' + key for key in current.resolved_services}

    class InterruptingJournal(JsonProductJournal):
        def save(self, checkpoint):
            super().save(checkpoint)
            if checkpoint.stage == stop:
                raise StopAfterSave

    def adapter():
        return FixtureInstallation(root, manifests, None, None, SubprocessProcessRunner())

    initial = adapter()
    reference = binding.prepare(initial)
    assert reference is not None
    expected = ProductPlan(source=source, target=target, manifest=manifest, manifest_token=original.token,
                           adoption=False, configuration_source=reference,
                           resource_bytes=2147483648 + binding.reserve_bytes(reference))

    def service(journal=JsonProductJournal):
        installation = adapter() if journal_path.exists() else initial
        storage = journal(journal_path, source_binder=installation.bind_configuration)
        return ProductUpgradeService(manifests, installation, storage, FixtureRuntime(),
                                     operation_lock=JsonInstallationOperationLock(root))

    consent = LiveConsent(True, confirmed=True)
    assert await service().preview(VERSION) == expected.preview()
    assert not journal_path.exists() and not active.exists() and manifests.load() == original
    if stop:
        try:
            await service(InterruptingJournal).run(VERSION, consent=consent)
        except StopAfterSave:
            pass
        else:
            raise AssertionError('Missing interruption')
        os.environ.pop('TSW_INFRA_ROOT')
        assert manifests.load() == original and active.is_symlink() == (stop == 'switched')
        assert (await service().preview(VERSION, recovery=True))['checkpoint'] == stop
        try:
            await service().run(VERSION, consent=consent)
        except LifecycleStateError as error:
            assert '--recover' in str(error)
        else:
            raise AssertionError('Implicit recovery')
    result = await service().run(VERSION, consent=consent, recovery=bool(stop))
    os.environ.pop('TSW_INFRA_ROOT', None)
    assert result['status'] == 'completed'
    assert JsonProductJournal(journal_path).load().stage == 'completed'
    snapshot = manifests.load()
    assert snapshot.manifest == expected.committed_manifest()
    pointer = active.lstat().st_ino
    assert (await service().run(VERSION, consent=consent))['status'] == 'no_op'
    assert active.lstat().st_ino == pointer and manifests.load() == snapshot
    assert (active / 'infra' / PROVIDER).read_bytes() == override.read_bytes() == changed
    assert marker.read_bytes() == data
    check_tree(root, SOURCE)
    check_tree(active / 'code', TARGET)
    launcher = state / 'product/tiny-swarm-world'
    report = subprocess.run([launcher, 'product', 'version', '--json'], cwd=state,
                            capture_output=True, timeout=60, text=True)
    if report.returncode:
        raise RuntimeError('Launcher failed', report.returncode)
    inspected = json.loads(report.stdout)
    assert inspected['status'] == 'inspected'
    assert inspected['manifest'] == snapshot.manifest.model_dump(mode='json')


def main():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and 'microsoft' in os.uname().release.lower()):
        raise SystemExit('Requires WSL Python 3.12 -I -S -B')
    bare, dependencies = (Path(arg).resolve(strict=True) for arg in sys.argv[1:])
    home = Path.home().resolve()
    distro = os.environ.get('WSL_DISTRO_NAME', '')
    os.umask(0o077)
    os.environ.clear()
    os.environ.update(HOME=str(home), PATH='/usr/bin:/bin', TMPDIR=str(home), WSL_DISTRO_NAME=distro,
                      GIT_CONFIG_NOSYSTEM='1',
                      GIT_CONFIG_GLOBAL='/dev/null', GIT_NO_REPLACE_OBJECTS='1', GIT_ALLOW_PROTOCOL='file',
                      PYTHONDONTWRITEBYTECODE='1', PIP_NO_INDEX='1')
    check_tree(Path.cwd(), TARGET)
    sys.path[:0] = [str(Path.cwd()), str(dependencies)]
    import modules.tsw_core.src  # noqa: F401

    for stop in (None, 'staging', 'switched'):
        with tempfile.TemporaryDirectory(dir=home) as scratch:
            asyncio.run(scenario(Path(scratch) / 'anchor', bare, dependencies, stop))
        print(json.dumps({'scenario': stop or 'normal', 'target': TARGET, 'repeat': 'no_op',
                          'production': 'refused', 'services': 'synthetic'}), flush=True)


if __name__ == '__main__':
    main()
