"""Product transport validation, preview isolation and consent regressions."""
from modules.tsw_core.tests.infrastructure.adapters.lifecycle.test_installation_operation_lock import use_fake_composition_locks
from contextlib import redirect_stdout, redirect_stderr
import io
import json
import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

from tiny_swarm_world.infrastructure.adapters.cli.dispatcher import main
from tiny_swarm_world.infrastructure.adapters.cli.parser import parse_args


class ProductCliTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        use_fake_composition_locks(self)

    async def test_check_dispatches_once_with_the_same_catalog_before_runtime(self):
        for suffix in ([], ['--json']):
            output = io.StringIO()
            with (self.subTest(suffix=suffix), redirect_stdout(output),
                  patch('tiny_swarm_world.infrastructure.adapters.cli.lifecycle.build_installation_lifecycle_service') as lifecycle,
                  patch('tiny_swarm_world.infrastructure.composition.build_product_upgrade') as build,
                  patch('tiny_swarm_world.infrastructure.adapters.cli.dispatcher.build_application_logger') as logger,
                  patch('builtins.input', side_effect=AssertionError('unexpected consent'))):
                result = {'product': {'status': 'preview'}, 'components': {'services': []}}
                service = build.return_value
                service.check = AsyncMock(return_value=result)
                await main(['update', '--check', *suffix])
                lifecycle.assert_called_once_with()
                build.assert_called_once_with(lifecycle=lifecycle.return_value)
                service.check.assert_awaited_once_with(lifecycle.return_value.catalog)
                service.run.assert_not_called()
                service.preview.assert_not_called()
                logger.assert_not_called()
                self.assertEqual(json.loads(output.getvalue()), result)

    def test_check_is_read_only_and_rejects_mixed_or_ambiguous_requests(self):
        workflow = parse_args(['update', '--check']).workflow
        self.assertFalse(workflow.mutating)
        self.assertFalse(workflow.destructive)
        self.assertTrue(workflow.implemented)
        invalid = [['update', '--ch'], ['update', '--', '--check'], ['update', '--check', '--check'],
                   ['update', '--check', '--json', '--json'], ['product', 'version', '--check'],
                   ['update', '--check', '--services', 'jenkins'], ['update', '--check', '--to', '0.5.0']]
        invalid.extend(['update', '--check', flag] for flag in (
            '--live', '--recover', '--approve-live', '--preview', '--apply', '--preflight', '--list-workflows'))
        for argv in invalid:
            with self.subTest(argv=argv), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                parse_args(argv)
            self.assertEqual(caught.exception.code, 2)

    async def test_component_requests_use_the_simple_route_before_runtime(self):
        for selection in ("jenkins", "--all"):
            with (self.subTest(selection=selection),
                  patch("tiny_swarm_world.infrastructure.adapters.cli.simple_components.run_simple_components",
                        new_callable=AsyncMock) as route):
                await main(["update", selection, "--json"])
                route.assert_awaited_once()
                self.assertEqual(route.await_args.args[0].workflow_action, selection)

    def test_on_demand_update_grammar(self):
        for command, action in (([], None), (["jenkins"], "jenkins"), (["--all"], "--all")):
            with self.subTest(command=command):
                args = parse_args(["update", *command])
                self.assertEqual(args.workflow_action, action)
                self.assertTrue(args.preview)
                self.assertFalse(args.live)
                self.assertFalse(args.approve_live)
        for command in (["--all", "swagger"], ["--all", "--to", "foo"], ["--live", "--preview"],
                        ["--approve-live"], ["--all", "--all"], ["--li"], ["--", "--all"],
                        ["--services", "swagger"], ["jenkins,swagger"], ["../jenkins"],
                        ["--live", "--live"], ["--to=latest"], ["--recover", "swagger", "--to", "other"]):
            with self.subTest(command=command), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                parse_args(["update", *command])
            self.assertEqual(caught.exception.code, 2)

    async def test_check_preserves_partial_json_and_fails_closed(self):
        with patch('tiny_swarm_world.infrastructure.composition.build_product_upgrade') as build:
            for status in ('unverified', 'unsupported'):
                result = {'product': {'status': status}, 'components': {'services': [{'service_id': 'jenkins'}]}}
                build.return_value.check = AsyncMock(return_value=result)
                output = io.StringIO()
                with self.subTest(status=status), redirect_stdout(output), self.assertRaises(SystemExit) as caught:
                    await main(['update', '--check', '--json'])
                self.assertEqual(caught.exception.code, 1)
                self.assertEqual(json.loads(output.getvalue()), result)

    async def test_check_sanitizes_unexpected_storage_failures(self):
        output = io.StringIO()
        with (patch('tiny_swarm_world.infrastructure.adapters.cli.lifecycle.build_installation_lifecycle_service',
                    side_effect=OSError('SECRET_SENTINEL')), redirect_stdout(output), self.assertRaises(SystemExit) as caught):
            await main(['update', '--check'])
        self.assertEqual(caught.exception.code, 1)
        self.assertEqual(json.loads(output.getvalue())['status'], 'blocked')
        self.assertNotIn('SECRET_SENTINEL', output.getvalue())

    def test_valid_preview_live_and_recovery_commands(self):
        for mode in (['--preview'], ['--live', '--approve-live'], ['--live', '--approve-live', '--recover']):
            args = parse_args(['product', 'upgrade', '--to', '0.5.0', *mode])
            self.assertTrue(args.product_upgrade_command)

    def test_invalid_targets_and_conflicting_options(self):
        invalid = [[], ['--to', '0.4.0', '--preview'], ['--to', '../0.5.0', '--preview'],
                   ['--to', '0.5.0'], ['--to', '0.5.0', '--preview', '--live'],
                   ['--to', '0.5.0', '--preview', '--approve-live'],
                   ['--to', '0.5.0', '--preview', '--services', 'jenkins'],
                   ['--to', '0.5.0', '--preview', '--stack', 'jenkins'],
                   ['--to', '0.5.0', '--preview', '--recover', '--adoption-manifest', 'inventory.json']]
        for options in invalid:
            with self.subTest(options=options), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                parse_args(['product', 'upgrade', *options])
            self.assertEqual(caught.exception.code, 2)

    def test_help_exposes_product_target_and_adoption_option(self):
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(SystemExit) as caught:
            parse_args(['product', 'upgrade', '--help'])
        self.assertEqual(caught.exception.code, 0)
        self.assertIn('--adoption-manifest', output.getvalue())

    async def test_preview_only_invokes_read_only_application_path(self):
        with patch('tiny_swarm_world.infrastructure.composition.build_product_upgrade') as build, redirect_stdout(io.StringIO()):
            build.return_value.preview = AsyncMock(return_value={'status': 'preview'})
            build.return_value.run = AsyncMock()
            await main(['product', 'upgrade', '--to', '0.5.0', '--preview'])
            build.return_value.preview.assert_awaited_once_with('0.5.0', recovery=False)
            build.return_value.run.assert_not_awaited()

    async def test_declined_consent_never_builds_release_or_runtime_adapters(self):
        with patch('builtins.input', return_value='no'), patch('tiny_swarm_world.infrastructure.composition.build_product_upgrade') as build:
            with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as caught:
                await main(['product', 'upgrade', '--to', '0.5.0', '--live'])
            self.assertEqual(caught.exception.code, 2)
            build.assert_not_called()

    async def test_error_does_not_echo_sensitive_adapter_details(self):
        with patch('tiny_swarm_world.infrastructure.composition.build_product_upgrade', side_effect=ValueError('SECRET_SENTINEL')):
            output = io.StringIO()
            with redirect_stdout(output), self.assertRaises(SystemExit):
                await main(['product', 'upgrade', '--to', '0.5.0', '--preview'])
            self.assertNotIn('SECRET_SENTINEL', output.getvalue())

    async def test_failure_after_switch_reports_failed_stage_instead_of_pre_mutation_block(self):
        from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError

        with patch('tiny_swarm_world.infrastructure.composition.build_product_upgrade') as build:
            build.return_value.run = AsyncMock(side_effect=LifecycleStateError('Manifest persistence unavailable.'))
            build.return_value.journal.load.return_value = SimpleNamespace(stage='committing')
            output = io.StringIO()
            with redirect_stdout(output), self.assertRaises(SystemExit):
                await main(['product', 'upgrade', '--to', '0.5.0', '--live', '--approve-live'])
            self.assertIn('"status": "failed"', output.getvalue())
            self.assertIn('"stage": "committing"', output.getvalue())
