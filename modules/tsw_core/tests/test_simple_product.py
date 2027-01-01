"""Exercise the public update command with a real installation inventory and journal."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, Mock, patch

from modules.tsw_core.tests.application.services.test_product_upgrade import POLICY, product_plan
from modules.tsw_core.tests.infrastructure.adapters.lifecycle.test_installation_operation_lock import FakeInstallationLock
from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.application.services.product_upgrade import ProductUpgradeService
from tiny_swarm_world.domain.lifecycle.product_upgrade import ProductCheckpoint, NATIVE_SOURCE
from tiny_swarm_world.infrastructure.adapters.cli.dispatcher import main
from tiny_swarm_world.infrastructure.adapters.lifecycle.manifest import JsonManifestRepository
from tiny_swarm_world.infrastructure.adapters.lifecycle.product_journal import JsonProductJournal


class SimpleProductTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.manifests = JsonManifestRepository(root / 'manifest.json')
        self.journal = JsonProductJournal(root / 'product-upgrade.json')
        original = product_plan()
        token = self.manifests.save(original.manifest, expected_token=None).token
        self.plan = original.model_copy(update={'manifest_token': token})
        self.installation = Mock()
        self.installation.successors.return_value = POLICY
        self.installation.plan.return_value = self.plan
        self.runtime = Mock(verify=AsyncMock(return_value={'portainer': 'stable-id'}))
        service = ProductUpgradeService(self.manifests, self.installation, self.journal, self.runtime,
                                        operation_lock=FakeInstallationLock())
        self.enterContext(patch('tiny_swarm_world.infrastructure.composition.build_product_upgrade', return_value=service))

    async def invoke(self, *args, exit_code=0, answer=None):
        output = io.StringIO()
        self.prompts = io.StringIO()
        with (redirect_stdout(output), redirect_stderr(self.prompts),
              patch('builtins.input', side_effect=answer or AssertionError('unexpected prompt'))):
            try:
                await main(['update', *args, '--json'])
            except SystemExit as error:
                self.assertEqual(error.code, exit_code, self.prompts.getvalue())
            else:
                self.assertEqual(exit_code, 0)
        return json.loads(output.getvalue())

    async def test_default_and_explicit_preview_report_impact_without_mutation(self):
        before = self.manifests.load()
        for args in ((), ('--preview', '--to', '0.5.0')):
            report = await self.invoke(*args)
            self.assertEqual(report['installed']['release'], '0.4.0')
            self.assertEqual(report['product_changes']['target']['product']['revision'], self.plan.target.product.revision)
            for key in ('resolved_services', 'availability_impact', 'state_changes', 'backup', 'recovery'):
                self.assertTrue(report[key])
        self.assertEqual(before, self.manifests.load())
        self.assertIsNone(self.journal.load())
        self.runtime.verify.assert_not_awaited()

    async def test_preview_precedes_consent_and_noop_reverifies_completed_target(self):
        def confirm(*_):
            self.assertIn(self.plan.target.product.revision, self.prompts.getvalue())
            self.runtime.verify.assert_not_awaited()
            return 'yes'

        self.assertEqual((await self.invoke('--live', answer=confirm))['status'], 'completed')
        self.assertEqual((await self.invoke())['status'], 'verification_required')
        self.assertEqual((await self.invoke('--live', '--approve-live'))['status'], 'no_op')
        self.assertEqual(self.manifests.load().manifest, self.plan.committed_manifest())
        self.installation.plan.assert_called_once_with('0.5.0')
        self.installation.activate.assert_called_once_with(self.plan)
        self.installation.verify_active.assert_called_once_with(self.plan)

    async def test_refusal_and_eof_never_open_a_journal(self):
        for answer in (lambda *_: 'no', EOFError()):
            self.assertEqual((await self.invoke('--live', answer=answer, exit_code=2))['status'], 'refused')
        self.assertIsNone(self.journal.load())
        self.runtime.verify.assert_not_awaited()

    async def test_drift_during_consent_blocks_before_runtime(self):
        def replace_inventory(*_):
            self.manifests.save(product_plan().manifest, expected_token=self.plan.manifest_token)
            return 'yes'

        report = await self.invoke('--live', answer=replace_inventory, exit_code=1)
        self.assertIn('changed', report['diagnostics'][0])
        self.assertIsNone(self.journal.load())
        self.runtime.verify.assert_not_awaited()

    async def test_new_journal_during_consent_is_never_adopted(self):
        def create_journal(*_):
            self.journal.save(ProductCheckpoint(plan=self.plan, stage='staged', service_identities={'portainer': 'stable-id'}))
            return 'yes'

        report = await self.invoke('--live', answer=create_journal, exit_code=1)
        self.assertEqual(report['stage'], 'staged')
        self.assertIn('changed', report['diagnostics'][0])
        self.runtime.verify.assert_not_awaited()

    async def test_interruption_requires_explicit_pinned_recovery(self):
        self.installation.stage.side_effect = LifecycleStateError('interrupted')
        report = await self.invoke('--live', '--approve-live', exit_code=1)
        self.assertEqual(report['stage'], 'staging')
        self.assertIn('tsw update --recover --preview', report['recovery'])
        await self.invoke('--live', exit_code=1)
        await self.invoke('--recover', '--to', '0.6.3', '--live', exit_code=1)
        self.installation.stage.side_effect = None
        self.assertEqual((await self.invoke('--recover', '--preview'))['checkpoint'], 'staging')
        self.assertEqual((await self.invoke('--recover', '--live', '--approve-live'))['status'], 'completed')
        self.installation.plan.assert_called_once_with('0.5.0')
        self.installation.activate.assert_called_once_with(self.plan)

    async def test_multiple_candidates_require_reviewed_selection(self):
        self.manifests.save(self.plan.committed_manifest(), expected_token=self.plan.manifest_token)
        report = await self.invoke('--live', exit_code=1)
        self.assertIn('--to', report['diagnostics'][0])
        await self.invoke('--to', '0.4.0', '--live', exit_code=1)
        self.installation.plan.assert_not_called()
        self.runtime.verify.assert_not_awaited()

    async def test_recovery_rechecks_release_before_asking_for_consent(self):
        original = ProductCheckpoint(plan=self.plan, stage='committing', service_identities={'portainer': 'stable-id'})
        self.journal.save(original)
        self.installation.validate.side_effect = LifecycleStateError('Release ref/content moved.')
        report = await self.invoke('--recover', '--live', exit_code=1)
        self.assertIn('moved', report['diagnostics'][0])
        self.assertEqual(self.journal.load(), original)
        self.runtime.verify.assert_not_awaited()

    async def test_changed_release_after_approval_never_reaches_activation(self):
        self.installation.validate.side_effect = LifecycleStateError('Release ref/content moved.')
        report = await self.invoke('--live', '--approve-live', exit_code=1)
        self.assertIn('moved', report['diagnostics'][0])
        self.installation.plan.assert_called_once_with('0.5.0')
        self.installation.validate.assert_called_once_with(self.plan)
        self.assertIsNone(self.journal.load())
        self.runtime.verify.assert_not_awaited()

    async def test_native_preview_only_grant_never_prompts_or_activates(self):
        source = NATIVE_SOURCE.product
        reviewed = NATIVE_SOURCE.model_copy(update={
            'product': source.model_copy(update={'release': 'reviewed', 'revision': 'c' * 40})})
        self.installation.successors.return_value = POLICY.model_copy(update={
            'host': 'native-linux', 'targets': (reviewed,)})
        self.installation.preview_wsl_successor.return_value = {'status': 'preview'}
        inventory = self.plan.manifest.model_copy(update={'product': source})
        self.manifests.save(inventory, expected_token=self.plan.manifest_token)
        report = await self.invoke('--preview')
        self.assertFalse(report['activation_allowed'])
        self.assertNotIn('windows', report)
        await self.invoke('--live', exit_code=1)
        self.installation.plan.assert_not_called()
        self.runtime.verify.assert_not_awaited()

    async def test_missing_inventory_recovery_and_unavailable_sources_fail_closed(self):
        await self.invoke('--recover', '--live', exit_code=1)
        self.installation.plan.side_effect = OSError('SECRET_SENTINEL')
        report = await self.invoke('--live', exit_code=1)
        self.assertNotIn('SECRET_SENTINEL', str(report))
        self.manifests.path.unlink()
        await self.invoke('--live', exit_code=1)
        self.assertIsNone(self.journal.load())
        self.runtime.verify.assert_not_awaited()
