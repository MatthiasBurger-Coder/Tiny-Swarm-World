"""Simple component CLI over synthetic policy with a mixed installed selection."""
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from modules.tsw_core.tests.domain.lifecycle.test_update_planning import update_fixture
from tiny_swarm_world.application.ports.lifecycle import ManifestSnapshot
from tiny_swarm_world.infrastructure import composition
from tiny_swarm_world.infrastructure.adapters.cli.simple_components import run_simple_components


class SimpleComponentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        catalog, manifest = update_fixture(("traefik", "jenkins"))
        # Only the synthetic stateless target is eligible. Keep Jenkins backup-dependent.
        services = tuple(item.model_copy(update={"update_transitions": tuple(
            transition.model_copy(update={"backup_required": False, "migrations": ()})
            for transition in item.update_transitions)})
            if item.service_id == "traefik" else item for item in catalog.services)
        self.lifecycle = SimpleNamespace(manifests=Mock(), catalog=Mock())
        self.lifecycle.manifests.load.return_value = ManifestSnapshot(manifest, "one")
        self.lifecycle.catalog.load.return_value = catalog.model_copy(update={"services": services})
        self.journal = Mock()
        self.journal.load.return_value = None
        self.executor = AsyncMock()
        self.executor.run.return_value = {"status": "completed", "stages": []}

    async def command(self, name, *, code=0, live=False, approve=False, recover=False):
        args = Namespace(workflow_action=name, to=None, live=live, approve_live=approve,
                         recover=recover, preview=not live, json=True)
        output = StringIO()
        self.errors = StringIO()
        with (patch.object(composition, "build_installation_lifecycle_service", return_value=self.lifecycle),
              patch.object(composition, "build_component_update_journal", return_value=self.journal),
              patch.object(composition, "build_component_update_execution", return_value=self.executor) as build,
              patch("tiny_swarm_world.infrastructure.adapters.cli.parser._node_provider_request_from_args", return_value=None),
              patch("builtins.input", return_value="no"),
              redirect_stdout(output), redirect_stderr(self.errors)):
            if code:
                with self.assertRaises(SystemExit) as caught:
                    await run_simple_components(args)
                self.assertEqual(caught.exception.code, code)
            else:
                await run_simple_components(args)
        if not (live and approve and code == 0):
            build.assert_not_called()
        self.lifecycle.manifests.save.assert_not_called()
        self.journal.save.assert_not_called()
        return json.loads(output.getvalue())

    async def test_all_shows_only_installed_services_and_preserves_complete_pins(self):
        preview = await self.command("--all")
        self.assertEqual(preview["status"], "preview")
        self.assertEqual(preview["requested_services"], ["traefik"])
        self.assertEqual({item["service_id"] for item in preview["exclusions"]},
                         {"jenkins", "nexus", "incus", "portainer"})
        item = preview["services"][0]
        self.assertTrue(item["availability_impact"])
        self.assertTrue(item["recovery_limit"])
        self.assertEqual(item["components"][0]["observed"]["image_digest"], "sha256:" + "a" * 64)
        self.assertEqual(item["components"][0]["target"]["image_digest"], "sha256:" + "b" * 64)

    async def test_jenkins_explains_backup_migration_before_runtime(self):
        result = await self.command("jenkins", live=True, approve=True, code=1)
        self.assertIn("backup", result["diagnostics"][0])
        self.assertIn("migration", result["diagnostics"][0])

    async def test_invalid_uninstalled_or_missing_journal_block_before_runtime(self):
        await self.command("unknown", code=2)
        await self.command("swagger", code=1)
        missing = await self.command("pulsar", code=1)
        self.assertIn("migration", missing["diagnostics"][0])
        await self.command("--all", recover=True, code=1)

    async def test_interrupted_inventory_cannot_be_applied(self):
        manifest = self.lifecycle.manifests.load().manifest
        self.lifecycle.manifests.load.return_value = ManifestSnapshot(manifest, "one", ("interrupted",))
        result = await self.command("--all", live=True, approve=True, code=1)
        self.assertEqual(result["diagnostics"], ["interrupted"])

    async def test_declined_named_update_preserves_stdout_json(self):
        result = await self.command("traefik", live=True, code=2)
        self.assertEqual(result["status"], "refused")
        self.assertIn("test-next", self.errors.getvalue())

    async def test_approved_batch_passes_only_exact_reviewed_selection(self):
        result = await self.command("--all", live=True, approve=True)
        self.assertEqual(result["status"], "completed")
        preview = json.loads(self.errors.getvalue())
        self.assertEqual(preview["exclusions"], result["exclusions"])
        call = self.executor.run.await_args
        self.assertEqual(call.args[0], ("traefik",))
        self.assertEqual(call.kwargs["review"].token, "one")
        self.assertTrue(call.kwargs["consent"].accepted)
