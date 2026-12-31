from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from modules.tsw_core.tests.support.checkout_manifest import isolate_checkout_manifest
from tiny_swarm_world.application.ports.lifecycle import LifecycleStateError
from tiny_swarm_world.infrastructure.adapters.lifecycle.manifest import JsonManifestRepository


class CheckoutManifestTests(TestCase):
    def test_only_checkout_is_redirected_and_cleanup_restores_constructor(self) -> None:
        default = Path.cwd() / ".tiny-swarm-world/installation/manifest.json"
        owner = TestCase()
        try:
            isolate_checkout_manifest(owner)
            isolated = JsonManifestRepository(default)
            self.assertNotEqual(isolated.path, default)
            self.assertIsNone(isolated.load().manifest)
            with TemporaryDirectory() as directory:
                explicit = Path(directory) / "manifest.json"
                explicit.write_text("invalid", encoding="utf-8")
                with self.assertRaises(LifecycleStateError):
                    JsonManifestRepository(explicit).load()
        finally:
            owner.doCleanups()
        self.assertFalse(isolated.path.parents[2].exists())
        self.assertEqual(JsonManifestRepository(default).path, default)
