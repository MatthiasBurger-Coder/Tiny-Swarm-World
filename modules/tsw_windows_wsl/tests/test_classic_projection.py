import hashlib
import json
import unittest
from pathlib import Path

from ruamel.yaml import YAML

from tiny_swarm_world.domain.host_environment import HostEnvironmentKind
from tiny_swarm_world.domain.preflight.resources import default_resource_profiles
from tiny_swarm_world.domain.preflight.setup_manifest import default_setup_manifest


class ClassicProjectionTests(unittest.TestCase):
    def test_windows_baseline_matches_wsl_service_access_and_public_ingress(self):
        module = Path(__file__).resolve().parents[1]
        core = module.parent / "tsw_core"
        baseline = json.loads((module / "classic.json").read_text(encoding="utf-8"))
        profile = default_resource_profiles(HostEnvironmentKind.WSL2)["service-access"]
        minimum = profile.minimum
        self.assertEqual(baseline["Recommended"], {
            "CpuThreads": profile.recommended.cpu_threads,
            "MemoryBytes": profile.recommended.memory_bytes,
            "FreeDiskBytes": profile.recommended.free_disk_bytes,
        })
        manifest = default_setup_manifest(service_profile="service-access")
        self.assertEqual(baseline["Services"], list(manifest.service_names))
        self.assertEqual(baseline["CpuThreads"], minimum.cpu_threads)
        self.assertEqual(baseline["MemoryBytes"], minimum.memory_bytes)
        self.assertEqual(baseline["FreeDiskBytes"], minimum.free_disk_bytes)
        ports = YAML(typ="safe").load(core / "infra/config/ports.yaml")
        self.assertEqual(baseline["IngressPorts"], [
            item["external_port"] for item in ports["ports"]
            if item["exposure"] == "public_ingress" and item["protocol"] == "tcp"
        ])
        for name, digest in baseline["Sources"].items():
            self.assertEqual(hashlib.sha256((core / name).read_bytes()).hexdigest().upper(), digest)
