"""Exercise an unpublished policy fixture without live or release authority."""
from contextlib import redirect_stderr, redirect_stdout
import json
from hashlib import sha256
from io import StringIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, Mock, patch

from modules.tsw_core.tests.domain.lifecycle.test_models import manifest_fixture
from modules.tsw_core.tests.domain.lifecycle.test_profile_lifecycle import intent_fixture
from modules.tsw_core.tests.infrastructure.adapters.lifecycle.test_installation_operation_lock import FakeInstallationLock
from modules.tsw_core.tests.infrastructure.adapters.lifecycle.test_product_upgrade import response
from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.application.services.product_upgrade import ProductUpgradeService
from tiny_swarm_world.domain.lifecycle import product_upgrade as policy
from tiny_swarm_world.infrastructure.adapters.lifecycle import release_policy as metadata
from tiny_swarm_world.domain.lifecycle.models import ProductIdentity, migrate_manifest_v1
from tiny_swarm_world.domain.lifecycle.profile_lifecycle import ProfileLifecycleCheckpoint, installation_manifest_sha256
from tiny_swarm_world.domain.preflight import LiveConsent
from tiny_swarm_world.infrastructure.adapters.cli.dispatcher import main
from tiny_swarm_world.infrastructure.adapters.cli.parser import parse_args
from tiny_swarm_world.infrastructure.adapters.lifecycle import wsl_bundle, wsl_source_tree, wsl_successor
from tiny_swarm_world.infrastructure.adapters.lifecycle.manifest import JsonManifestRepository
from tiny_swarm_world.infrastructure.adapters.lifecycle.product_installation import PreparedProductInstallation
from tiny_swarm_world.infrastructure.adapters.lifecycle.product_journal import JsonProductJournal
from tiny_swarm_world.infrastructure.adapters.lifecycle.product_source import OFFICIAL_REPOSITORY, OfficialProductSource

SOURCE = policy.WSL_BETA_SOURCE
TAG = 'beta-fixture'
TARGET = policy.ProductRelease(
    product=ProductIdentity(release=TAG, revision='d' * 40, dependency_lock='sha256:' + sha256(b'lock').hexdigest()),
    package_version='0.6.3', supported_manifest_schemas=(1, 2))


def publication(grant='preview', *, duplicate=False, native='none', windows='none'):
    document = json.loads((Path(__file__).resolve().parents[6] / 'modules/tsw_core/src/product-successors.json').read_text())
    row = dict(tag=TAG, revision=TARGET.product.revision, dependency_lock=TARGET.product.dependency_lock,
               package_version=TARGET.package_version, readers=[1, 2], wsl2=grant, windows=windows, native_linux=native)
    document['wsl_successors'] = [] if grant is None else [row] * (2 if duplicate else 1)
    return patch.object(metadata, '_read_bytes', return_value=json.dumps(document).encode())


class PublishedPolicyTests(unittest.TestCase):
    def test_isolated_rc11_controller_does_not_authorize_a_product_upgrade(self):
        tag = 'beta-1-wsl13-rc11'
        self.assertIsNone(metadata.wsl_successor(tag))
        self.assertIsNone(metadata.executable_wsl_successor(tag))
        for flags in (['--preview'], ['--live'], ['--live', '--recover']):
            with self.subTest(flags=flags), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                parse_args(['product', 'upgrade', '--to', tag, *flags])


class SuccessorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(publication())
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.source = OfficialProductSource()
        self.release = response(dict(tag_name=TAG, target_commitish=TARGET.product.revision,
                                     draft=False, prerelease=True, published_at='2026-01-01T00:00:00Z'))
        self.ref = response({'object': {'type': 'commit', 'sha': TARGET.product.revision}})
        self.project = response({})
        self.project.text = '[project]\nversion="0.6.3"'
        self.lock = response({})
        self.lock.content = b'lock'
        self.compare = response({'status': 'ahead', 'merge_base_commit': {'sha': SOURCE.product.revision}})
        tree = {'truncated': False, 'tree': [{'type': 'tree', 'mode': '040000', 'path': 'modules/tsw_core/infra',
                                              'sha': 'c4d9425787e505a689db4ba06f5e1b670d7ba9be'},
                                             {'type': 'blob', 'mode': '100644',
                                              'path': 'modules/tsw_core/infra/test', 'sha': 'e' * 40}]}
        self.responses = [self.release, self.ref, self.project, self.lock, self.compare, response(tree), response(tree)]

    def test_release_checks_pins_ancestry_and_infrastructure(self):
        with patch.object(self.source, '_get', side_effect=self.responses) as get:
            self.assertEqual(self.source.resolve(TAG), (TARGET, ()))
            self.assertIn(SOURCE.product.revision + '...' + TARGET.product.revision, get.call_args_list[4].args[0])
        for item, change in (
                (self.release, {'draft': True}), (self.release, {'published_at': None}),
                (self.release, {'target_commitish': 'a' * 40}),
                (self.ref, {'object': {'type': 'commit', 'sha': 'b' * 40}}),
                (self.compare, {'merge_base_commit': {'sha': 'f' * 40}}),
                (self.compare, {'status': 'behind'}), (self.responses[-1], {'tree': []}),
                (self.responses[-1], {'tree': self.responses[-1].json.return_value['tree'] + [
                    {'type': 'commit', 'mode': '160000', 'path': 'modules/tsw_core/infra/submodule'}]})):
            with self.subTest(change=change), patch.dict(item.json.return_value, change), \
                    patch.object(self.source, '_get', side_effect=self.responses), self.assertRaises(LifecycleStateError):
                self.source.resolve(TAG)
        self.lock.content = b'wrong'
        with patch.object(self.source, '_get', side_effect=self.responses), self.assertRaises(LifecycleStateError):
            self.source.resolve(TAG)

    def test_release_and_activation_are_independent(self):
        prefix = ['product', 'upgrade', '--to', TAG]
        self.assertTrue(parse_args(prefix + ['--preview']).preview)
        with redirect_stderr(StringIO()):
            for options in (['--live', '--approve-live'], ['--preview', '--recover'],
                            ['--preview', '--adoption-manifest', 'inventory.json']):
                with self.assertRaises(SystemExit):
                    parse_args(prefix + options)
            with publication(None), self.assertRaises(SystemExit):
                parse_args(prefix + ['--preview'])
        for source, target in ((TARGET, TARGET), (SOURCE, TARGET.model_copy(update={'package_version': 'other'}))):
            with self.assertRaises(ValueError):
                policy.admit_release_pair(source, target, metadata.reviewed_successors())

    async def test_preview_error_never_suggests_unavailable_recovery(self):
        for error in (LifecycleStateError('inspect --recover --preview'), ValueError('private'), OSError('private')):
            with self.subTest(error=type(error)), redirect_stdout(StringIO()) as output, \
                    patch('tiny_swarm_world.infrastructure.composition.build_product_upgrade', side_effect=error), \
                    self.assertRaises(SystemExit) as stopped:
                await main(['product', 'upgrade', '--to', TAG, '--preview', '--json'])
            self.assertEqual(stopped.exception.code, 1)
            self.assertFalse(json.loads(output.getvalue())['activation_allowed'])
            self.assertNotIn('--recover', output.getvalue())
            self.assertNotIn('private', output.getvalue())

    def fixture(self, *, host='wsl2', catalog=None):
        source = policy.successor_source(host)
        root = self.root
        directory = root / '.tiny-swarm-world/installation'
        directory.parent.mkdir(mode=0o700)
        directory.mkdir(mode=0o700)
        intent = intent_fixture()
        profile = intent.profile.model_copy(update={'controller_revision': source.product.revision,
                                                   'product_source_revision': source.product.revision})
        inventory = manifest_fixture()
        if catalog is not None:
            components = tuple(item for service in catalog.services if service.service_id in inventory.resolved_services
                               for item in service.components)
            inventory = inventory.model_copy(update={'components': components})
        manifest = migrate_manifest_v1(inventory).model_copy(update={
            'host': host, 'installation_id': profile.installation_id, 'installation_profile': profile.profile,
            'checkpoint_reference': 'profile-' + profile.operation_id, 'product': source.product})
        creation = ProfileLifecycleCheckpoint(
            intent=intent.model_copy(update={'profile': profile}), stage='completed', previous_stage='completed',
            instance_uuid='11111111-1111-1111-1111-111111111111', installation_committed=True,
            installation_manifest_sha256=installation_manifest_sha256(manifest), observation_sha256='a' * 64)
        self.enterContext(patch.object(wsl_successor, 'JsonProfileLifecycleJournal')).return_value.load.return_value = creation
        manifests = JsonManifestRepository(directory / 'manifest.json')
        manifests.save(manifest, expected_token=None)
        journal = JsonProductJournal(directory / 'product-upgrade.json')
        adapter = PreparedProductInstallation(root, manifests, Mock(), self.source, Mock())
        (root / 'pyproject.toml').write_text(self.project.text)
        (root / 'requirements.lock').write_bytes((Path(__file__).resolve().parents[6] / 'requirements.lock').read_bytes())
        self.commands = {'status': '', '--show-toplevel': str(root), 'remote': OFFICIAL_REPOSITORY,
                         'config': 'remote.origin.url\n' + OFFICIAL_REPOSITORY + '\0', 'ls-tree': self.listing(),
                         'HEAD': source.product.revision, 'HEAD^{tree}': 'bb74dd6a503369f6017196bf960da9bf234a5314'}
        if host == 'native-linux':
            self.commands['HEAD^{tree}'] = 'ece63a47453c31e9278721e46b2b94c57d8d787e'
            self.enterContext(patch.object(wsl_source_tree, 'NATIVE_LISTING_SHA256', wsl_source_tree.LISTING_SHA256))
            self.compare.json.return_value['merge_base_commit']['sha'] = source.product.revision
            for tree in self.responses[-2:]:
                tree.json.return_value['tree'][0]['sha'] = '495612ea5b40eceda47446567a1917c4bd84bc9d'
        def command(args):
            if 'status' in args:
                self.assertIn('--no-optional-locks', args)
            if '--includes' in args and 'included' in self.commands:
                return self.commands['included']
            return self.commands[next(key for key in self.commands if key in args)]
        adapter._command = command
        adapter._host_and_resources = Mock()
        self.enterContext(patch.dict('os.environ', {'TSW_INFRA_ROOT': ''}))
        self.enterContext(patch.object(self.source, '_get', side_effect=self.responses * 2))
        return ProductUpgradeService(manifests, adapter, journal, Mock(), operation_lock=Mock())

    async def test_native_successor_cli_rechecks_official_ancestry_and_preserves_inventory_when_offline(self):
        from tiny_swarm_world.infrastructure.adapters.lifecycle.catalog import NativeComponentCatalog
        from tiny_swarm_world.infrastructure.composition_lifecycle import build_installation_lifecycle_service

        catalog = NativeComponentCatalog(Path(__file__).resolve().parents[6]).load()
        service = self.fixture(host='native-linux', catalog=catalog)
        lifecycle = build_installation_lifecycle_service(self.root)
        before = service.manifests.path.read_bytes()
        self.assertEqual(service.installation.successors().candidates(service.manifests.load().manifest), ())
        with (publication('none', native='preview'),
              patch('tiny_swarm_world.infrastructure.adapters.cli.lifecycle.build_installation_lifecycle_service',
                    return_value=lifecycle),
              patch.object(NativeComponentCatalog, 'load', return_value=catalog),
              patch.object(PreparedProductInstallation, '_command', side_effect=service.installation._command),
              patch.object(PreparedProductInstallation, '_host_and_resources'),
              patch.object(OfficialProductSource, '_get', side_effect=self.responses * 2) as get,
              redirect_stdout(StringIO()) as output):
            await main(['update', '--check', '--json'])
            result = json.loads(output.getvalue())
            self.assertEqual(result['installed']['revision'], policy.NATIVE_SOURCE.product.revision)
            item = result['product']['targets'][0]
            self.assertEqual(item['target'], TAG)
            self.assertFalse(item['preview']['activation_allowed'])
            self.assertIn(policy.NATIVE_SOURCE.product.revision + '...' + TARGET.product.revision,
                          get.call_args_list[4].args[0])
            get.side_effect = LifecycleStateError('Official release unavailable.')
            with redirect_stdout(StringIO()) as offline, self.assertRaises(SystemExit) as stopped:
                await main(['update', '--check', '--json'])
            self.assertEqual(stopped.exception.code, 1)
            self.assertEqual(json.loads(offline.getvalue())['product']['status'], 'unverified')
        self.assertEqual(service.manifests.path.read_bytes(), before)
        self.assertFalse(service.journal.path.exists())

    async def test_native_activation_grant_cannot_be_borrowed_from_wsl_or_preview(self):
        service = self.fixture(host='native-linux')
        with self.assertRaises(LifecycleStateError):
            await service.preview(TAG)
        with publication('execute', native='preview'), self.assertRaises(LifecycleStateError):
            await service.run(TAG, consent=LiveConsent(True, confirmed=True))
        service.operation_lock.assert_not_called()
        self.source._get.assert_not_called()
        with publication('none', native='execute'):
            self.assertEqual(service.installation.plan(TAG).source, policy.NATIVE_SOURCE)
        with publication('none', native='preview'), patch.dict(self.commands, {'HEAD': SOURCE.product.revision}), \
                self.assertRaises(LifecycleStateError):
            await service.preview(TAG)

    async def test_windows_management_cannot_borrow_a_guest_grant(self):
        service = self.fixture()
        with patch.dict('os.environ', {'TSW_WSL_MANAGEMENT_REVISION': 'e' * 40}):
            with publication('execute'):
                self.assertIsNone(service.installation.successors().preview(TAG))
            with publication('execute', windows='preview'):
                self.assertEqual(service.installation.successors().preview(TAG), TARGET)
                self.assertIsNone(service.installation.successors().execution(TAG))

    async def test_preview_requires_original_and_never_takes_a_lease(self):
        service = self.fixture()
        result = await service.preview(TAG)
        self.assertFalse(result['activation_allowed'])
        self.assertEqual(result['product_changes']['source']['product']['revision'], SOURCE.product.revision)
        self.assertEqual(result['product_changes']['target']['product']['revision'], TARGET.product.revision)
        self.assertFalse(service.journal.path.exists())
        with self.assertRaises(LifecycleStateError):
            await service.run(TAG, consent=LiveConsent(True, confirmed=True))
        self.assertEqual(service.operation_lock.mock_calls, [])
        with self.assertRaises(LifecycleStateError):
            await service.preview(TAG, recovery=True)
        duplicate = self.commands['config'] + 'remote.origin.url\n\0'
        with patch.dict(self.commands, {'config': duplicate}), self.assertRaises(LifecycleStateError):
            await service.preview(TAG)
        for key in ('remote', 'config', 'HEAD^{tree}', 'status', 'ls-tree'):
            with patch.dict(self.commands, {key: 'drift'}), self.assertRaises(LifecycleStateError):
                await service.preview(TAG)
        snapshot = service.manifests.load()
        for update in ({'host': 'native-linux'}, {'installation_profile': None}, {'service_preset': 'service-access'}):
            with self.assertRaises(LifecycleStateError):
                wsl_successor.require_original_commitment(self.root, snapshot.manifest.model_copy(update=update))

    def bundle_fixture(self):
        service = self.fixture()
        bundle = self.root / 'source.bundle'
        bundle.write_bytes(b'fixture')
        self.enterContext(patch.multiple(wsl_bundle, _BUNDLE_PATH=re.compile(r'/.+\.bundle'),
                                         _SIZE=7, _SHA256=sha256(b'fixture').hexdigest()))
        self.commands.update(remote=str(bundle), config='remote.origin.url\n' + str(bundle) + '\0')
        return service, bundle

    async def test_exact_bundle_only_permits_initial_preview(self):
        service, bundle = self.bundle_fixture()
        result = await service.preview(TAG)
        self.assertEqual(result['source_origin'], 'verified-wsl-bundle')
        self.assertNotIn('--recover', result['recovery'])
        self.assertNotIn(str(bundle), str(result))
        self.assertFalse(result['activation_allowed'])
        self.assertFalse(service.journal.path.exists())
        with self.assertRaises(LifecycleStateError):
            service.installation.plan(TAG)
        with self.assertRaises(LifecycleStateError):
            service.installation.plan('0.5.0')
        with self.assertRaises(LifecycleStateError):
            service.installation.preview_wsl_successor('0.6.3')
        with self.assertRaises(LifecycleStateError):
            await service.preview(TAG, recovery=True)
        with self.assertRaises(LifecycleStateError):
            await service.run(TAG, consent=LiveConsent(True, confirmed=True))
        self.assertEqual(service.operation_lock.mock_calls, [])

    async def test_bundle_rejects_substitution_and_drift_before_returning_preview(self):
        service, bundle = self.bundle_fixture()
        with patch.dict(self.commands, {'included': self.commands['config'] * 2}), self.assertRaises(LifecycleStateError):
            await service.preview(TAG)
        for invalid in (b'changed', b'fixture-extra'):
            bundle.write_bytes(invalid)
            with self.assertRaises(LifecycleStateError):
                await service.preview(TAG)
        bundle.write_bytes(b'fixture')
        other = self.root / 'copy'
        bundle.rename(other)
        bundle.symlink_to(other)
        with self.assertRaises(LifecycleStateError):
            await service.preview(TAG)
        bundle.unlink()
        bundle.hardlink_to(other)
        with self.assertRaises(LifecycleStateError):
            await service.preview(TAG)
        other.unlink()
        other.write_bytes(b'fixture')
        service.installation._host_and_resources.side_effect = lambda plan: other.replace(bundle)
        with self.assertRaises(LifecycleStateError):
            await service.preview(TAG)
        service.installation._host_and_resources.assert_called_once()
        self.assertFalse(service.journal.path.exists())

    async def test_bundle_does_not_authorize_regular_validation(self):
        service, bundle = self.bundle_fixture()
        self.enterContext(publication('execute'))
        with patch.dict(self.commands, {'remote': OFFICIAL_REPOSITORY,
                                        'config': 'remote.origin.url\n' + OFFICIAL_REPOSITORY + '\0'}):
            plan = service.installation.plan(TAG)
        with self.assertRaises(LifecycleStateError):
            service.installation.validate(plan)
        with patch.dict(self.commands, {'remote': OFFICIAL_REPOSITORY}), self.assertRaises(LifecycleStateError):
            await service.preview(TAG)
        with self.assertRaises(LifecycleStateError):
            with wsl_bundle.preview_origin(service.installation):
                bundle.write_bytes(b'changed')

    def listing(self):
        source = self.root / 'modules/source.py'
        source.parent.mkdir()
        source.write_bytes(b'hello\n')
        listing = '100644 blob ce013625030ba8dba906f756967f9e9ca394464a\tmodules/source.py\0'
        self.enterContext(patch.object(wsl_source_tree, 'LISTING_SHA256', sha256(listing.encode()).hexdigest()))
        return listing

    def test_clean_index_does_not_authorize_hidden_worktree_changes(self):
        service = self.fixture()
        source = self.root / 'modules/source.py'
        extra = source.with_name('ignored.py')
        for suffix in ('.py', '.pyc', '.so', '.pth'):
            hidden = extra.with_suffix(suffix)
            hidden.write_bytes(source.read_bytes())
            with self.subTest(suffix=suffix), self.assertRaises(LifecycleStateError):
                service.installation.plan(TAG)
            hidden.unlink()
        package = source.with_name('ignored_package')
        package.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(LifecycleStateError):
            service.installation.plan(TAG)
        package.unlink()
        source.chmod(0o755)
        with self.assertRaises(LifecycleStateError):
            service.installation.plan(TAG)
        source.chmod(0o644)
        source.write_bytes(b'other\n')
        with self.assertRaises(LifecycleStateError):
            service.installation.plan(TAG)
        original = self.root / 'original'
        original.write_bytes(b'hello\n')
        source.unlink()
        source.symlink_to(original)
        with self.assertRaises(LifecycleStateError):
            service.installation.plan(TAG)

    def execution_service(self):
        service = self.fixture()
        self.enterContext(publication('execute'))
        self.source._get.side_effect = self.responses * 20
        prefix = ['product', 'upgrade', '--to', TAG]
        self.assertTrue(parse_args(prefix + ['--live', '--recover']).recover)
        service.operation_lock = FakeInstallationLock()
        operation = Mock(verify_effective_routes=AsyncMock())
        service.profile_runtime_factory = AsyncMock(return_value=operation)
        service.runtime.verify = AsyncMock(return_value={'stack': 'id'})
        adapter = service.installation
        adapter.stage = Mock()
        adapter.migrate = Mock()
        adapter.verify_product = Mock()
        adapter.verify_target_runtime = Mock()
        adapter.activate = Mock(side_effect=lambda plan: self.activate_fixture(adapter))
        return service

    async def test_successor_apply_preserves_services_and_requires_unique_approval(self):
        service = self.execution_service()
        consent = LiveConsent(True, confirmed=True)
        with publication('execute', duplicate=True):
            with self.assertRaises(LifecycleStateError):
                await service.run(TAG, consent=consent)
        service.installation.stage.assert_not_called()
        before = service.manifests.load().manifest
        self.assertEqual((await service.run(TAG, consent=consent))['status'], 'completed')
        self.assertEqual(service.manifests.load().manifest, before.model_copy(update={'product': TARGET.product}))
        self.assertEqual(service.journal.load().stage, 'completed')

    async def test_successor_requires_explicit_recovery_after_staging_failure(self):
        service = self.execution_service()
        consent = LiveConsent(True, confirmed=True)
        service.installation.stage.side_effect = [RuntimeError('interrupted'), None]
        with self.assertRaisesRegex(RuntimeError, 'interrupted'):
            await service.run(TAG, consent=consent)
        with self.assertRaisesRegex(LifecycleStateError, 'explicit --recover'):
            await service.run(TAG, consent=consent)
        self.assertEqual((await service.preview(TAG, recovery=True))['checkpoint'], 'staging')
        self.assertEqual((await service.run(TAG, consent=consent, recovery=True))['status'], 'completed')
        service.installation.activate.assert_called_once()

    async def test_executable_successor_recovers_after_manifest_commit_then_verifies_no_op(self):
        service = self.execution_service()
        adapter = service.installation
        consent = LiveConsent(True, confirmed=True)
        self.assertEqual((await service.preview(TAG))['status'], 'preview')
        self.assertEqual((await service.run(TAG, consent=LiveConsent(False)))['status'], 'refused')
        self.assertIsNone(service.journal.load())
        save = service.journal.save

        def stop_before_completion(checkpoint):
            if checkpoint.stage == 'completed':
                raise RuntimeError('lost power')
            save(checkpoint)

        with patch.object(service.journal, 'save', stop_before_completion), self.assertRaisesRegex(RuntimeError, 'lost power'):
            await service.run(TAG, consent=consent)
        self.assertEqual((await service.preview(TAG, recovery=True))['checkpoint'], 'committing')
        self.assertEqual((await service.run(TAG, consent=consent, recovery=True))['status'], 'completed')
        self.assertEqual((await service.preview(TAG))['status'], 'verification_required')
        result = await service.run(TAG, consent=consent)
        self.assertEqual((result['status'], result['product']['revision']), ('no_op', TARGET.product.revision))
        adapter.stage.assert_called_once()
        adapter.activate.assert_called_once()
        service.runtime.verify.return_value = {'stack': 'changed'}
        with self.assertRaises(LifecycleStateError):
            await service.run(TAG, consent=consent)

    def executable_fixture(self):
        service = self.fixture()
        self.enterContext(publication('execute'))
        self.source._get.side_effect = self.responses * 20
        plan = service.installation.plan(TAG)
        checkpoint = policy.ProductCheckpoint(plan=plan, stage='admitted', service_identities={'stack': 'id'})
        service.journal.save(checkpoint)
        return service, checkpoint

    def test_persisted_upgrade_requires_exact_plan_origin_commitment_and_checkout(self):
        service, checkpoint = self.executable_fixture()
        adapter, plan = service.installation, checkpoint.plan
        adapter.validate(plan)
        with publication(), self.assertRaises(LifecycleStateError):
            adapter.validate(plan)
        for key in ('config', 'remote', 'HEAD^{tree}', 'ls-tree'):
            with self.subTest(key=key), patch.dict(self.commands, {key: 'drift'}), self.assertRaises(LifecycleStateError):
                adapter.validate(plan)
        with patch.object(wsl_successor, 'JsonProfileLifecycleJournal') as creation:
            creation.return_value.load.return_value = None
            with self.assertRaises(LifecycleStateError):
                adapter.validate(plan)
        with self.assertRaises(LifecycleStateError):
            adapter.validate(plan.model_copy(update={'manifest_token': 'a' * 64}))
        service.manifests.path.write_bytes(service.manifests.path.read_bytes() + b' ')
        with self.assertRaises(LifecycleStateError):
            adapter.validate(plan)
        service.journal.path.chmod(0o644)
        with self.assertRaisesRegex(LifecycleStateError, 'Unsafe product checkpoint'):
            adapter.validate(plan)

    def test_manifest_switch_during_admission_is_refused(self):
        service, checkpoint = self.executable_fixture()
        plan = checkpoint.plan
        service.installation._host_and_resources.side_effect = lambda _: service.manifests.save(
            plan.committed_manifest(), expected_token=plan.manifest_token)
        with self.assertRaisesRegex(LifecycleStateError, 'wsl2 manifest changed'):
            service.installation.validate(plan)

    def test_switch_and_commit_crash_windows_require_matching_activation_and_manifest(self):
        service, checkpoint = self.executable_fixture()
        adapter, plan = service.installation, checkpoint.plan

        def validate(stage):
            service.journal.save(checkpoint.model_copy(update={'stage': stage}))
            adapter.validate(plan)

        for stage in ('staging', 'staged', 'migrating', 'migrated', 'verifying', 'verified', 'switching'):
            validate(stage)
        with self.assertRaises(LifecycleStateError):
            validate('switched')
        activation = self.activate_fixture(adapter)
        with self.assertRaises(LifecycleStateError):
            validate('verified')
        for stage in ('switching', 'switched', 'committing'):
            validate(stage)
        with self.assertRaises(LifecycleStateError):
            validate('completed')
        service.manifests.save(plan.committed_manifest(), expected_token=plan.manifest_token)
        for stage in ('switching', 'switched'):
            with self.assertRaises(LifecycleStateError):
                validate(stage)
        validate('committing')
        validate('completed')
        adapter._verify_checkout.assert_called_with(plan)
        adapter.verify_active.assert_called_with(plan)
        (activation / 'infra').unlink()
        (activation / 'infra').symlink_to(self.root)
        with self.assertRaises(LifecycleStateError):
            validate('completed')

    def activate_fixture(self, adapter):
        state = adapter.state
        state.mkdir(mode=0o700, exist_ok=True)
        for folder in ('activations', 'releases', 'infra'):
            (state / folder).mkdir(mode=0o700)
        activation = state / 'activations' / TARGET.product.revision
        activation.mkdir(parents=True)
        (state / 'active').symlink_to(activation)
        for name, folder in (('code', 'releases'), ('infra', 'infra')):
            path = state / folder / TARGET.product.revision
            path.mkdir(parents=True)
            (activation / name).symlink_to(path)
        adapter._verify_checkout = Mock()
        adapter.verify_active = Mock()
        return activation

    async def test_completed_journal_cannot_grant_preview_or_session_on_drift(self):
        service = self.fixture()
        adapter = service.installation
        with publication('execute'):
            plan = adapter.plan(TAG)
        checkpoint = policy.ProductCheckpoint(plan=plan, stage='completed', service_identities={})
        service.journal.save(checkpoint)
        for recover in (False, True):
            with self.assertRaises(LifecycleStateError):
                await service.preview(TAG, recovery=recover)
        original = service.manifests.load()
        with self.assertRaises(LifecycleStateError):
            wsl_successor.verify_session_transition(adapter, checkpoint, original)
        committed = service.manifests.save(plan.committed_manifest(), expected_token=original.token)
        activation = self.activate_fixture(adapter)
        wsl_successor.verify_session_transition(adapter, checkpoint, committed)
        adapter.verify_active.assert_called_once_with(plan)
        with self.assertRaises(LifecycleStateError):
            wsl_successor.verify_session_transition(adapter, checkpoint.model_copy(update={'stage': 'switched'}), committed)
        (activation / 'code').unlink()
        (activation / 'code').symlink_to(self.root)
        with self.assertRaises(LifecycleStateError):
            wsl_successor.verify_session_transition(adapter, checkpoint, committed)
