"""Isolated guest provisioning tests. No real Incus, systemd or trust changes."""
import datetime
import importlib.util
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from modules.tsw_windows_wsl.access import install_units, nodes

HAS_CRYPTO = importlib.util.find_spec("cryptography") is not None
if HAS_CRYPTO:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from modules.tsw_windows_wsl import wsl_access as access
    from modules.tsw_windows_wsl.access import authority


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

    def test_legacy_relay_or_open_internal_port_blocks_stdio(self):
        with patch.object(install_units, "systemctl", side_effect=["active", "not-found", "not-found"]), \
                patch.object(install_units.subprocess, "check_output", side_effect=[b"*:54443", b""]) as read:
            with self.assertRaisesRegex(ValueError, "previous HTTPS relay"):
                install_units.check_transport()
            read.assert_not_called()
            with self.assertRaisesRegex(ValueError, "listener"):
                install_units.check_transport()
            install_units.check_transport()
            read.assert_called_with(["/usr/bin/ss", "-ltnH", "sport = :54443"], timeout=5)

    def test_foreign_listener_is_rejected(self):
        with self.assertRaises(RuntimeError):
            nodes.check_listener(['LISTEN 0 64 0.0.0.0:443 *:* users:(("other",pid=1))'])


@unittest.skipUnless(HAS_CRYPTO, "Requires guest python3-cryptography")
class GuestTests(unittest.TestCase):
    def test_apply_checks_storage_before_binding_or_tls_work(self):
        args = unittest.mock.Mock(distro="Guest", apply=True, prepare_binding=True,
                                  export=False, initialize_crl=False, tls_root=Path("/mnt/d/tls"),
                                  ca_sha256="a" * 64)
        with (
            patch.dict(os.environ, {"WSL_DISTRO_NAME": "Guest"}, clear=True),
            patch.object(os, "geteuid", return_value=1000),
            patch.object(Path, "read_text", side_effect=["wsl2", "systemd"] * 2),
            patch.object(access.workspace, "check_state", side_effect=[ValueError("state"), None]),
            patch.object(access.workspace, "probe"),
            patch.object(access.workspace, "check_tls", side_effect=ValueError("tls")) as tls,
            patch.object(access.binding, "prepare") as prepare,
            patch.object(install_units, "check_transport") as transport,
        ):
            with self.assertRaisesRegex(ValueError, "state"):
                access.run(args)
            args.prepare_binding = False
            with self.assertRaisesRegex(ValueError, "tls"):
                access.run(args)
            tls.assert_called_once_with(args.tls_root)
            prepare.assert_not_called()
            transport.assert_not_called()

    def test_guest_dns_rejects_mixed_answers_and_missing_routes(self):
        local = (2, 1, 6, "", ("127.0.0.1", 443))
        with patch.object(socket, "getaddrinfo", return_value=[local]) as lookup:
            access.check_guest_dns()
            self.assertEqual(lookup.call_count, 5)
            lookup.return_value = [local, (2, 1, 6, "", ("192.0.2.1", 443))]
            with self.assertRaisesRegex(ValueError, "Unexpected guest DNS"):
                access.check_guest_dns()
            lookup.side_effect = socket.gaierror()
            with self.assertRaisesRegex(ValueError, "lookup failed"):
                access.check_guest_dns()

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

    def test_transient_startup_retries_but_trust_failure_stops(self):
        with patch.object(access.time, "sleep"), patch.object(authority, "public_bundle",
                side_effect=[ConnectionRefusedError(), {"ok": True}, ValueError("CA")]) as action:
            self.assertTrue(access.export_when_ready(None, "")["ok"])
            with self.assertRaises(ValueError):
                access.export_when_ready(None, "")
            self.assertEqual(action.call_count, 3)

    def mock_guest(self):
        self.enterContext(patch.object(install_units.os, "geteuid", return_value=0))
        self.enterContext(patch.object(install_units.subprocess, "check_output", return_value="wsl"))
        self.enterContext(patch.object(install_units, "check_transport"))
        self.enterContext(patch.object(Path, "read_text", return_value="wsl2"))
        self.enterContext(patch.object(nodes, "inventory", return_value=[]))
        self.enterContext(patch.object(nodes, "listeners",
                                      return_value=['LISTEN 0 64 127.0.0.1:443 *:* users:(("incusd",pid=2))']))

    @staticmethod
    def systemctl(*args, **kwargs):
        if "FragmentPath" in args:
            return "/etc/systemd/system/" + args[-1]
        if "LoadState" in args:
            return "not-found"
        return {"is-active": "active", "is-enabled": "enabled"}.get(args[0], "")

    def test_already_active_is_noop_and_foreign_state_blocks(self):
        self.mock_guest()
        with patch.object(install_units, "compare", return_value=True), \
                patch.object(install_units, "systemctl", side_effect=self.systemctl) as ctl:
            install_units.install({}, True)
            self.assertNotIn("enable", [call.args[0] for call in ctl.call_args_list])
            ctl.side_effect = ["/foreign"]
            with self.assertRaises(ValueError):
                install_units.install({}, True)

    def test_fresh_guest_preview_writes_nothing_and_apply_preserves_existing_files(self):
        self.mock_guest()
        with tempfile.TemporaryDirectory() as temp, \
                patch.object(install_units, "systemctl", side_effect=self.systemctl) as ctl, \
                patch.object(install_units, "files") as files, \
                patch.object(install_units, "compare", side_effect=[False, False, True, False]):
            target = Path(temp) / "nodes.py"
            files.return_value = {target: b"original"}
            install_units.install({}, False)
            self.assertFalse(target.exists())
            install_units.install({}, True)
            self.assertEqual(target.read_bytes(), b"original")
            ctl.assert_any_call("enable", "--now", install_units.START)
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
