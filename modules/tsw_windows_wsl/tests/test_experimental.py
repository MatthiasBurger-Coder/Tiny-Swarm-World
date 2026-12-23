from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from modules.tsw_windows_wsl import experimental as exp
from modules.tsw_windows_wsl import session_inventory
from modules.tsw_windows_wsl.access import binding
from tiny_swarm_world.infrastructure import composition_platform
from tiny_swarm_world.infrastructure.adapters.preflight import windows_wsl_bridge_state as heartbeat


class SessionInventoryTests(unittest.TestCase):
    def test_only_fresh_same_session_proof_reaches_bridge_validation(self):
        inventory = dict(schema_version=1, fingerprint="observed")
        proof = dict(Logon="1-245", Started=100, Inventory=inventory)
        with patch.object(session_inventory.time, "time", return_value=200), \
                patch.object(exp, "inspect_bridge", return_value=True) as inspect:
            for change in (dict(Logon="1-244"), dict(Started=79), dict(Started=201),
                           dict(Started=True), dict(Inventory=dict(inventory, fingerprint=""))):
                self.assertFalse(session_inventory.verify(proof | change, "1-245"))
            inspect.assert_not_called()
            self.assertTrue(session_inventory.verify(proof, "1-245"))
            inspect.assert_called_once_with(inventory)
            inspect.return_value = False
            self.assertFalse(session_inventory.verify(proof, "1-245"))


class HeartbeatTests(unittest.TestCase):
    def setUp(self):
        self.inventory = dict(ownership="owned", action=None, blockers=[], distro="guest",
                              observed_address="192.0.2.1", bridge_ready=True, routing_ready=True, agent_ready=True)
        now = datetime.now(UTC)
        self.state = dict(
            generatedAt=(now - timedelta(seconds=2)).isoformat(), agentStatus="ready", driftReasons=[],
            wslIp=self.inventory["observed_address"], listenAddress="127.0.0.1",
            contractVersion=2, agentMode="windows-service", serviceName="TinySwarmWorldWslBridge",
            bundleId="A" * 64, bundleHashes={name: "B" * 64 for name in heartbeat.WINDOWS_WSL_BRIDGE_BUNDLE_FILES},
            mappings=[dict(listenPort=p, connectPort=p) for p in exp.PORTS],
        )
        self.updated = dict(self.state, generatedAt=now.isoformat())
        self.pending = dict(self.state, generatedAt=(now - timedelta(seconds=1)).isoformat(),
                            agentStatus="degraded", driftReasons=["reconcile_in_progress"])

    def check_reads(self, expected, *states, waits=0):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.touch()
            with patch.object(exp, "WINDOWS_WSL_BRIDGE_STATE", path), \
                    patch.object(Path, "read_text", side_effect=[json.dumps(s) for s in states]) as read, \
                    patch.object(heartbeat, "_current_wsl_ipv4", return_value="192.0.2.1"), \
                    patch.object(heartbeat.time, "sleep") as sleep, patch.object(exp, "bundle_matches", return_value=True):
                self.assertIs(exp.verify_heartbeat(Path(tmp), self.inventory, "guest"), expected)
                self.assertEqual(read.call_count, len(states))
                self.assertEqual(sleep.call_count, waits)

    def test_only_transient_reconcile_can_settle(self):
        self.check_reads(True, self.pending, self.pending, self.updated, self.updated, waits=2)
        self.check_reads(False, *([self.pending] * 5), waits=4)
        self.check_reads(False, dict(self.pending, driftReasons=["foreign_mapping"]))
        self.check_reads(False, dict(self.pending, wslIp="192.0.2.2"))

    def test_changed_generation_requires_a_stable_recheck(self):
        self.check_reads(True, self.state, self.updated, self.updated, self.updated)
        self.check_reads(True, self.state, self.pending, self.pending, self.updated, self.updated, waits=1)
        self.check_reads(False, self.state, self.updated, self.updated, self.state)
        self.check_reads(False, self.state, dict(self.updated, driftReasons=["foreign_mapping"]))
        self.check_reads(False, self.state, dict(self.updated, mappings=[]))
        self.check_reads(False, self.state, self.updated, dict(self.updated, contractVersion=1))

    def test_inventory_blockers_remain_fatal(self):
        self.inventory["blockers"] = ["collision"]
        self.check_reads(False, self.state)


class ExperimentalTests(unittest.TestCase):
    def test_binding_repeat_and_changed_guest(self):
        from tiny_swarm_world.infrastructure.host_bindings import windows_bridge_binding

        with TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaisesRegex(ValueError, "Explicit guest"):
                binding.prepare(root, "auto", True)
            binding.prepare(root, "A", False)
            self.assertFalse(list(root.iterdir()))
            binding.prepare(root, "A", True)
            target = root / ".tiny-swarm-world/wsl-host-binding"
            manifest = target / "host-bindings.json"
            with patch.dict(os.environ, {"TSW_HOST_BINDINGS_PATH": str(manifest)}, clear=True):
                resolved = windows_bridge_binding(root)
            self.assertEqual(resolved.config, target / binding.CONFIG)
            self.assertEqual(set(resolved.identity_assets), {target / name for name in (*binding.MEMBERS, binding.CONFIG)})
            self.assertEqual(json.loads(resolved.config.read_text())["listenAddress"], "127.0.0.1")
            self.assertIn("verified", binding.prepare(root, "A", True))
            with self.assertRaises(ValueError):
                binding.prepare(root, "B", True)
            resolved.script.chmod(0o666)
            with self.assertRaisesRegex(ValueError, "ownership"):
                binding.prepare(root, "A", True)
            resolved.script.chmod(0o600)
            extra = resolved.script.with_name("extra.ps1")
            extra.write_text("foreign")
            with self.assertRaisesRegex(ValueError, "Unexpected"):
                binding.prepare(root, "A", True)
            self.assertEqual(extra.read_text(), "foreign")

    def test_failed_staging_and_foreign_target(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            parent = root / ".tiny-swarm-world"
            with patch.object(binding, "verify", side_effect=ValueError("drift")), self.assertRaises(ValueError):
                binding.prepare(root, "A", True)
            self.assertEqual(list(parent.iterdir()), [])
            target = parent / "wsl-host-binding"
            target.symlink_to(root)
            with self.assertRaises(ValueError):
                binding.prepare(root, "A", True)
            self.assertTrue(target.is_symlink())

    def test_setup_and_recovery_export_only_missing_traefik_names(self):
        from tiny_swarm_world.domain.configuration.configuration_contract import TRAEFIK_SECRET_NAME_DEFAULTS

        cert = "TSW_TRAEFIK_TLS_CERT_SECRET_NAME"
        initial = {cert: "operator_cert", "TSW_TRAEFIK_TLS_KEY_SECRET_NAME": ""}
        expected = {**TRAEFIK_SECRET_NAME_DEFAULTS, cert: initial[cert]}

        def verify_exports(command):
            self.assertEqual(dict(os.environ), expected)
            raise SystemExit(1)

        with patch.dict(os.environ, initial, clear=True), patch.object(exp, "cli", side_effect=verify_exports):
            for recovery in ([], ["--recover"]):
                with self.assertRaises(SystemExit):
                    exp.main(["--live", "--approve-live", *recovery])
                self.assertEqual(dict(os.environ), initial)

    def test_explicit_consent_and_scoped_dispatch(self):
        baseline = exp.setup_host_factory.get()
        self.assertIsNone(baseline)
        with patch.object(exp, "cli") as cli:
            for args in ([], ["--live"], ["--approve-live"], ["--live", "--approve-live", "cleanup"]):
                with self.assertRaises(SystemExit):
                    exp.main(args)
            cli.assert_not_called()
            for recovery in ([], ["--recover"]):
                def check(command):
                    self.assertIs(exp.setup_host_factory.get(), exp.experimental_host)
                    self.assertEqual(command, ["setup", "run", "--live", "--approve-live",
                                               *recovery, "--service-profile", "service-access"])
                    raise SystemExit(1)

                cli.side_effect = check
                with self.assertRaises(SystemExit):
                    exp.main(["--live", "--approve-live", *recovery])
                self.assertIs(exp.setup_host_factory.get(), baseline)

    def test_default_and_experimental_bindings_are_disjoint(self):
        consent = exp.LiveConsent(True, confirmed=True)
        default = composition_platform.build_host_preparation_service(consent)
        self.assertEqual(set(default.adapters), {exp.HostEnvironmentKind.NATIVE_LINUX})
        detector = Mock()
        detector.detect.return_value.remediation = ()
        with patch.object(exp, "build_host_environment_detector", return_value=detector), \
                patch.object(exp, "inspect_bridge", side_effect=[True, False]) as inspect:
            service = exp.experimental_host(consent)
            for kind in (exp.HostEnvironmentKind.NATIVE_LINUX, exp.HostEnvironmentKind.UNKNOWN_UNSUPPORTED):
                detector.detect.return_value.environment = kind
                self.assertFalse(service.prepare().succeeded)
            detector.detect.return_value.environment = exp.HostEnvironmentKind.WSL2
            self.assertFalse(exp.experimental_host(exp.LiveConsent(False)).prepare().succeeded)
            self.assertFalse(service.cleanup().succeeded)
            inspect.assert_not_called()
            self.assertTrue(service.prepare().succeeded)
            self.assertFalse(service.verify().succeeded)
            self.assertEqual(inspect.call_count, 2)

    def test_inventory_must_match(self):
        state = dict(ownership="owned", action=None, blockers=[], distro="guest", observed_address="10.0.0.2",
                     bridge_ready=True, routing_ready=True, agent_ready=True)
        self.assertTrue(exp.ready(state, "guest", "10.0.0.2"))
        for key, value in dict(ownership="foreign", action="refresh", blockers=["collision"], distro="other",
                               observed_address="10.0.0.3", agent_ready=False, routing_ready=False).items():
            self.assertFalse(exp.ready({**state, key: value}, "guest", "10.0.0.2"))

    def test_stale_heartbeat_is_rejected(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "state.json"
            path.write_text(json.dumps(dict(generatedAt="2000-01-01T00:00:00Z", wslIp="10.0.0.2")))
            status = exp.windows_wsl_bridge_status(
                root, exp.PORTS, state_path=path, current_wsl_ipv4=lambda: "10.0.0.2",
                reconcile_retry_attempts=0,
            )
            self.assertFalse(status.prepared)
            self.assertEqual(status.reason, "state_stale_by_age")

    def test_inventory_failure_cannot_trigger_mutation_or_leak_details(self):
        with patch.object(exp, "inspect_bridge", side_effect=OSError("private detail")), \
                patch.object(exp.WindowsNetworkPreparation, "apply") as apply:
            adapter = exp.ExperimentalHost()
            for result in (adapter.prepare(), adapter.verify(), adapter.cleanup()):
                self.assertEqual(result.status, exp.HostPreparationStatus.BLOCKED)
                self.assertFalse(result.changed)
                self.assertNotIn("private detail", result.message)
            apply.assert_not_called()

    def test_hash_shape_alone_does_not_authorize_bundle(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / exp.CONFIG).write_text(json.dumps(exp.expected_config("guest")))
            (root / "script").write_bytes(b"reviewed")
            hashes = {p.name: exp.digest(p).upper() for p in root.iterdir()}
            with patch.object(exp, "FILES", {"script": exp.digest(root / "script")}):
                self.assertTrue(exp.bundle_matches(root, "guest", hashes))
                self.assertFalse(exp.bundle_matches(root, "wrong", hashes))
                self.assertFalse(exp.bundle_matches(root, "guest", {**hashes, "script": "A" * 64}))
                (root / "script").write_bytes(b"changed")
                self.assertFalse(exp.bundle_matches(root, "guest", hashes))
