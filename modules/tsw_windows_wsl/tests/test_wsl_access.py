"""Isolated guest provisioning tests. No real Incus, systemd or trust changes."""
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from modules.tsw_windows_wsl.access import https, nodes

HAS_CRYPTO = importlib.util.find_spec("cryptography") is not None
if HAS_CRYPTO:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from modules.tsw_windows_wsl import wsl_access as access
    from modules.tsw_windows_wsl.access import authority, binding, install_units


class NetworkTests(unittest.TestCase):
    def test_boot_refuses_replaced_worker_before_starting_any_node(self):
        pins = {name: {key: name for key in nodes.KEYS} for name in nodes.NAMES}
        rows = [dict(name=name, config=tags.copy(), status="Stopped") for name, tags in pins.items()]
        rows[1]["config"]["volatile.uuid"] = "replacement"
        with patch.object(nodes, "PINS") as source, patch.object(nodes, "inventory", return_value=rows), \
                patch.object(nodes.subprocess, "run") as start:
            source.read_text.return_value = json.dumps(pins)
            with self.assertRaisesRegex(RuntimeError, "identity changed"):
                nodes.main()
            start.assert_not_called()

    def test_only_redirected_gateway_connections(self):
        guest, gateway = "192.0.2.3", "192.0.2.1"
        def original(port):
            return b"\x02\x00" + port.to_bytes(2, "big") + socket.inet_aton(guest) + bytes(8)
        self.assertTrue(https.allowed(gateway, original(443), guest, gateway))
        self.assertFalse(https.allowed(gateway, original(54443), guest, gateway))
        self.assertFalse(https.allowed(guest, original(443), guest, gateway))
        self.assertFalse(https.allowed(gateway, original(443), gateway, gateway))
        rules = https.rules(guest, gateway)
        self.assertIn('iifname "eth0" ip saddr 192.0.2.1 ip daddr 192.0.2.3 tcp dport 443', rules)
        self.assertIn("tcp dport 54443 drop", rules)

    def test_foreign_listener_is_rejected(self):
        with self.assertRaises(RuntimeError):
            nodes.check_listener(['LISTEN 0 64 0.0.0.0:443 *:* users:(("other",pid=1))'])

    def test_stop_does_not_remove_foreign_table(self):
        with patch.object(https.sys, "argv", ["relay", "stop"]), patch.object(https, "HANDLE") as handle, \
                patch.object(https, "table_handle", return_value="23"), patch.object(https, "read") as read:
            handle.read_text.return_value = "22"
            https.main()
            read.assert_not_called()


@unittest.skipUnless(HAS_CRYPTO, "Requires guest python3-cryptography")
class GuestTests(unittest.TestCase):
    def test_controller_drift_and_dirty_tree_block_elevation(self):
        cp = {"intent": {"profile": {"controller_revision": "a" * 40}}}
        with patch.object(access.subprocess, "check_output",
                          side_effect=["b" * 40, "a" * 40, b" M changed", "a" * 40, b""]):
            with self.assertRaisesRegex(ValueError, "original installation"):
                access.original_checkout(cp)
            with self.assertRaisesRegex(ValueError, "clean checkout"):
                access.original_checkout(cp)
            access.original_checkout(cp)

    def test_pins_reject_drift_pending_and_port_collisions(self):
        ids = {name: str(i + 1) for i, name in enumerate(sorted(nodes.NAMES))}
        profile = {"installation_id": "install", "operation_id": "op"}
        cp = dict(schema_version=1, stage="completed", pending_action=None,
                  intent=dict(node_name="swarm-manager", profile=profile, catalog_ports=[443]),
                  instance_uuid=ids["swarm-manager"], worker_uuids={k: v for k, v in ids.items() if "worker" in k})
        rows = [dict(name=name, status="Running", config={"volatile.uuid": value,
                "user.tiny_swarm_world.installation_id": "install", "user.tiny_swarm_world.operation_id": "op"})
                for name, value in ids.items()]
        self.assertEqual(set(access.pinned(cp, rows)), nodes.NAMES)
        for override in (dict(stage="recoverable"), dict(pending_action="worker-start"), dict(instance_uuid="new"),
                         dict(intent={**cp["intent"], "catalog_ports": [443, 54443]})):
            with self.assertRaises(ValueError):
                access.pinned({**cp, **override}, rows)

    def test_binding_repeat_and_changed_guest(self):
        raw = {name: name.encode() for name in binding.MEMBERS}
        hashes_by_name = {name: hashlib.sha256(data).hexdigest() for name, data in raw.items()}
        def archive(args, **kwargs):
            return raw[args[-1].split(":", 1)[1]]
        with tempfile.TemporaryDirectory() as folder, patch.object(binding, "MEMBERS", hashes_by_name), \
                patch.object(binding.subprocess, "check_output", side_effect=archive):
            root = Path(folder)
            binding.prepare(root, "A", False)
            self.assertFalse(list(root.iterdir()))
            binding.prepare(root, "A", True)
            self.assertIn("verified", binding.prepare(root, "A", True))
            with self.assertRaises(ValueError):
                binding.prepare(root, "B", True)

    def test_transient_startup_retries_but_trust_failure_stops(self):
        with patch.object(access.time, "sleep"), patch.object(authority, "public_bundle",
                side_effect=[ConnectionRefusedError(), {"ok": True}, ValueError("CA")]) as action:
            self.assertTrue(access.export_when_ready(None, "")["ok"])
            with self.assertRaises(ValueError):
                access.export_when_ready(None, "")
            self.assertEqual(action.call_count, 3)

    def test_already_active_is_noop_and_foreign_state_blocks(self):
        with patch.object(install_units.os, "geteuid", return_value=0), \
                patch.object(https, "read", return_value="wsl"), patch.object(Path, "read_text", return_value="wsl2"), \
                patch.object(nodes, "inventory", return_value=[]), patch.object(nodes, "listeners",
                return_value=['LISTEN 0 64 127.0.0.1:443 *:* users:(("incusd",pid=2))']), \
                patch.object(install_units, "compare", return_value=True), patch.object(https, "HANDLE") as handle, \
                patch.object(https, "table_handle", return_value="3"), patch.object(install_units, "systemctl") as ctl:
            def observed(*args, **kwargs):
                if "FragmentPath" in args:
                    return "/etc/systemd/system/" + args[-1]
                if "DropInPaths" in args:
                    return ""
                return {"is-active": "active", "is-enabled": "enabled"}[args[0]]
            ctl.side_effect = observed
            handle.read_text.return_value = "3"
            install_units.install({}, True)
            handle.read_text.return_value = "4"
            with self.assertRaises(ValueError):
                install_units.install({}, True)

    def test_fresh_guest_preview_writes_nothing_and_apply_preserves_existing_files(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(install_units.os, "geteuid", return_value=0), \
                patch.object(https, "read", side_effect=lambda command, *args: "wsl" if "virt" in command else ""), \
                patch.object(Path, "read_text", return_value="wsl2"), patch.object(nodes, "inventory", return_value=[]), \
                patch.object(nodes, "listeners", return_value=['LISTEN 0 64 127.0.0.1:443 *:* users:(("incusd",pid=2))']), \
                patch.object(https, "table_handle", return_value=None), patch.object(https, "HANDLE") as handle, \
                patch.object(https, "addresses", return_value=("192.0.2.3", "192.0.2.1")), \
                patch.object(install_units.subprocess, "run") as nft, patch.object(install_units, "systemctl") as ctl, \
                patch.object(install_units, "relay_owned", return_value=True), patch.object(install_units, "files") as files, \
                patch.object(install_units, "compare", side_effect=[False, False, True, False]):
            handle.exists.return_value = False
            target = Path(temp) / "nodes.py"
            files.return_value = {target: b"original"}
            def observed(*args, **kwargs):
                if "FragmentPath" in args:
                    return "/etc/systemd/system/" + args[-1]
                return "not-found" if "LoadState" in args else ""
            ctl.side_effect = observed
            install_units.install({}, False)
            self.assertFalse(target.exists())
            self.assertIn("--check", nft.call_args.args[0])
            install_units.install({}, True)
            self.assertEqual(target.read_bytes(), b"original")
            ctl.assert_any_call("enable", "--now", install_units.RELAY)
            target.write_bytes(b"other")
            with self.assertRaises(FileExistsError):
                install_units.install({}, True)
            self.assertEqual(target.read_bytes(), b"other")

    def test_first_crl_requires_consent_and_never_resets_history(self):
        now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Disposable issuer")])
        builder = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                   .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=2)))
        ca = (builder.serial_number(1).add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
                                                     critical=False).sign(key, hashes.SHA256()))
        leaf = builder.serial_number(2).sign(key, hashes.SHA256())
        with tempfile.TemporaryDirectory() as directory, patch.object(authority, "certificates", return_value=(ca, leaf)):
            root = Path(directory)
            for filename in ("ca.crt", "ca-bundle.pem", "tls.crt", "tls.key"):
                (root / filename).touch()
            private = root / "ca.key"
            private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                  serialization.NoEncryption()))
            private.chmod(0o600)
            with self.assertRaises(ValueError):
                authority.public_bundle(root, "")
            previous_mask = os.umask(0o002)
            try:
                first = authority.public_bundle(root, "", True)
            finally:
                os.umask(previous_mask)
            for filename in ("1.crl", "1.pem", "ledger.json"):
                self.assertEqual((root / "revocation" / filename).stat().st_mode & 0o777, 0o600)
            self.assertEqual(first["expires"], ca.not_valid_after_utc.isoformat())
            self.assertEqual(first, authority.public_bundle(root, "", True))
            ledger = root / "revocation/ledger.json"
            record = json.loads(ledger.read_text())
            record["revoked"] = ["2"]
            ledger.write_text(json.dumps(record))
            with self.assertRaises(ValueError):
                authority.public_bundle(root, "", True)
            self.assertEqual(json.loads(ledger.read_text()), record)
