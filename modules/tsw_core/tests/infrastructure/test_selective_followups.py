"""Selection boundaries across WSL bridge, credentials and public direct access."""
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tiny_swarm_world.infrastructure.adapters.preflight.stdio_bridge import PLATFORM_PORTS
from tiny_swarm_world.infrastructure.adapters.repositories.port_registry_yaml_repository import PortRegistryYamlRepository
from tiny_swarm_world.infrastructure.adapters.repositories.compose_file_repository_yaml import ComposeFileRepositoryYaml
from tiny_swarm_world.infrastructure.composition_runtime import _with_infisical_post_apply_steps, _deployment_stack_environment

ROOT = Path(__file__).resolve().parents[4]


class SelectiveFollowupTests(TestCase):
    def test_stdio_port_allowlist_matches_platform_tcp_registry(self):
        registry = PortRegistryYamlRepository(ROOT / "modules/tsw_core/infra/config/ports.yaml").load()
        ports = {entry.external_port for entry in registry.mappings
                 if entry.external_port is not None and entry.protocol == "tcp"}
        self.assertEqual(tuple(sorted(ports)), PLATFORM_PORTS)

    def test_infisical_synchronizes_before_jenkins_without_dashboard(self):
        infisical = SimpleNamespace(service_stack=SimpleNamespace(stack_name="infisical"))
        jenkins = SimpleNamespace(service_stack=SimpleNamespace(stack_name="jenkins"))
        sync = object()
        self.assertEqual(_with_infisical_post_apply_steps((infisical, jenkins), (sync,)),
                         (infisical, sync, jenkins))

    def test_minimal_ignores_invalid_unselected_image_override_and_has_direct_access(self):
        with patch.dict("os.environ", {"TSW_JENKINS_IMAGE": "invalid image reference"}):
            repository = ComposeFileRepositoryYaml(resolved_services=("incus", "portainer"), write_logs=False)
            inventory = repository.get_image_inventory()
            self.assertEqual({item.service_name.split(":")[0] for item in inventory.requirements}, {"portainer"})
            access = repository.get_effective_access_model().to_dict()
            self.assertEqual(access["routes"], [])
            self.assertEqual(access["gateway_public_ingress_ports"], [])
            self.assertEqual(access["service_access_links"][0]["url"], "http://localhost:10001")

    def test_minimal_does_not_validate_an_unused_registry_configuration(self):
        from tiny_swarm_world.domain.deployment import ServiceStackProfile

        with patch("tiny_swarm_world.infrastructure.composition_runtime._swarm_registry_endpoint", side_effect=ValueError("unselected registry")) as endpoint:
            environment = _deployment_stack_environment(ServiceStackProfile.DEFAULT, ("incus", "portainer"))
        endpoint.assert_not_called()
        self.assertNotIn("jenkins", environment)
