"""Keep offline composition tests independent of the installed checkout."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tiny_swarm_world.infrastructure.adapters.lifecycle.manifest import JsonManifestRepository


def isolate_checkout_manifest(test: TestCase) -> None:
    checkout = Path(__file__).resolve().parents[4]
    relative = Path(".tiny-swarm-world/installation/manifest.json")
    temporary = Path(test.enterContext(TemporaryDirectory())) / relative
    initialize = JsonManifestRepository.__init__

    def initialize_fixture(repository: JsonManifestRepository, path: Path) -> None:
        initialize(repository, temporary if path.absolute() == checkout / relative else path)

    test.enterContext(patch.object(JsonManifestRepository, "__init__", initialize_fixture))
