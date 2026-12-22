"""Exercise the same relay proof in preflight and the generated root guard."""
import copy
import hashlib
import json
import subprocess
import unittest
from unittest.mock import Mock, patch

from modules.tsw_core.tests.test_network_preparation import BRIDGE, PACKAGE, ROOT, nft_fixture
from tiny_swarm_world.application.ports.network_preparation import NetworkPreparationFailure
from tiny_swarm_world.infrastructure.adapters.network_preparation import firewall_inventory, forwarding, wsl_relay
from tiny_swarm_world.infrastructure.adapters.network_preparation.linux_plan import LinuxPlanner
from tiny_swarm_world.infrastructure.adapters.network_preparation.persistence_guard import render_guard
from tiny_swarm_world.infrastructure.adapters.network_preparation.preservation import firewall_foreign
from tiny_swarm_world.infrastructure.adapters.network_preparation.wsl_relay import WslRelay

SAVED = "*filter\n:INPUT ACCEPT [0:0]\n:OUTPUT ACCEPT [0:0]\n:FORWARD ACCEPT [0:0]\nCOMMIT\n"


def evidence():
    service = dict(LoadState="loaded", ActiveState="active", SubState="running", NeedDaemonReload="no",
                   FragmentPath="/etc/systemd/system/tsw566-n26-https.service", DropInPaths="", MainPID="22", InvocationID="abc")
    address = ["192.0.2.2", "192.0.2.1"]
    entries = WslRelay.expected(*address)
    for index, entry in enumerate(entries, 1):
        next(iter(entry.values()))["handle"] = index
    entries[3]["rule"]["expr"][4]["counter"] = {"bytes": 8, "packets": 1}
    return [service, address, "1", WslRelay.unit, WslRelay.script, {"nftables": entries}]


class RelayTests(unittest.IsolatedAsyncioTestCase):
    def test_asset_pins_and_native_bytes(self):
        assets = ROOT / "modules/tsw_windows_wsl/access"
        for name, pin in (("https.py", WslRelay.script), ("https.service", WslRelay.unit)):
            self.assertEqual(hashlib.sha256((assets / name).read_bytes()).hexdigest(), pin)
        native = render_guard((BRIDGE,), False, absent=True)
        self.assertEqual(hashlib.sha256(native.encode()).hexdigest(),
                         "f3015b9d4e70536f30cd43781ea33a8d979b0af32db6aae0ec521d3aa6bbe901")

    async def test_complete_relay_preserved_only_on_wsl(self):
        proof = evidence()
        snapshot = nft_fixture()
        snapshot["nftables"].extend(copy.deepcopy(proof[-1]["nftables"]))
        proof[-1]["nftables"][3]["rule"]["expr"][4]["counter"]["bytes"] += 1
        with (patch.object(firewall_inventory, "ufw_status", return_value="Status: absent"),
              patch(PACKAGE + ".runtime.command", return_value="nf_tables"),
              patch(PACKAGE + ".runtime.json_command", return_value=snapshot),
              patch.object(wsl_relay, "observe_relay", return_value=proof),
              patch(PACKAGE + ".runtime.privileged", return_value=SAVED)):
            with self.assertRaisesRegex(NetworkPreparationFailure, "Unrecognized native"):
                await firewall_inventory.inventory((BRIDGE,))
            result = await firewall_inventory.inventory((BRIDGE,), is_wsl=True)
            result["desired_rules"] = ()
            self.assertEqual(firewall_foreign(result)[2], firewall_inventory.stable_nft(snapshot)["nftables"])
            snapshot["nftables"].append({"chain": {"family": "ip", "table": "other", "hook": "input"}})
            with self.assertRaisesRegex(NetworkPreparationFailure, "Unrecognized native"):
                await firewall_inventory.inventory((BRIDGE,), is_wsl=True)

    async def test_absence_needs_no_privilege(self):
        with patch(PACKAGE + ".runtime.privileged") as read:
            self.assertEqual(await wsl_relay.project(nft_fixture()), nft_fixture())
            read.assert_not_awaited()

    def test_reject_spoofing_drift_and_partial_ownership(self):
        entries = evidence()[-1]["nftables"]
        for change in (
            lambda p: p[0].update(ActiveState="inactive"),
            lambda p: p[0].update(DropInPaths="/override.conf"),
            lambda p: p[1].reverse(),
            lambda p: p.__setitem__(2, "9"),
            lambda p: p.__setitem__(3, "changed"),
            lambda p: p.__setitem__(4, "changed"),
            lambda p: p[-1]["nftables"][1]["chain"].update(handle=42),
        ):
            proof = evidence()
            change(proof)
            with self.assertRaises(NetworkPreparationFailure):
                WslRelay.verify(entries, proof)
        for change in (
            lambda rows: rows.pop(),
            lambda rows: rows.reverse(),
            lambda rows: rows.append(rows[4]),
            lambda rows: rows[1]["chain"].update(prio=-100),
            lambda rows: rows[3]["rule"]["expr"][5]["redirect"].update(port=443),
            lambda rows: rows[4]["rule"]["expr"].pop(4),
            lambda rows: rows[5]["rule"]["expr"].pop(),
        ):
            proof = evidence()
            rows = proof[-1]["nftables"]
            change(rows)
            with self.assertRaises(NetworkPreparationFailure):
                WslRelay.verify(rows, proof)

    def test_preserve_exact_legacy_guard_only(self):
        planner = LinuxPlanner(ROOT, ROOT, {})
        settings = {"ufw": False, "status": "Status: absent", "desired_rules": ()}
        current = {**settings, "is_wsl": True}
        for compatibility in (True, False):
            old = forwarding.render_script((BRIDGE,), {**settings, "compatibility": compatibility})
            installed = Mock(exists=True, content=old)
            with patch(PACKAGE + ".files.observe", return_value=installed):
                self.assertEqual(planner._forwarding_content((BRIDGE,), current), old)
                installed.content += b"# foreign"
                self.assertEqual(planner._forwarding_content((BRIDGE,), current), forwarding.render_script((BRIDGE,), current))

    def test_generated_guard_rechecks_the_relay(self):
        proof = evidence()
        snapshot = nft_fixture()
        snapshot["nftables"].extend(proof[-1]["nftables"])
        outputs = {"iptables": "nf_tables", "systemctl": "", "iptables-save": SAVED, "nft": json.dumps(snapshot)}

        def run(args, **kwargs):
            if args == ["/usr/bin/systemd-detect-virt"]:
                output = "wsl"
            elif args[0] == "systemctl" and "tsw566-n26-https.service" in args:
                output = "\n".join(f"{key}={value}" for key, value in proof[0].items())
            elif args[0] == "/usr/sbin/ip":
                output = ('[{"dev":"eth0","gateway":"192.0.2.1"}]' if "route" in args else
                          '[{"addr_info":[{"family":"inet","local":"192.0.2.2","prefixlen":24}]}]')
            elif args[0] == "nft" and "table" in args:
                output = json.dumps(proof[-1])
            elif args[0] == "ip":
                output = ('[{"dev":"eth0"}]' if "route" in args else
                          json.dumps([{"addr_info": [{"family": "inet", "local": BRIDGE.gateway, "prefixlen": 24}]}]))
            else:
                output = outputs[args[0]]
            return subprocess.CompletedProcess(args, 0, output, "")

        guard = render_guard((BRIDGE,), False, absent=True, is_wsl=True)
        source = guard.split("\n", 1)[1].rsplit("\nTSW_GUARD", 1)[0]
        definitions, checks = source.split("\nbridges = ", 1)
        scope = {}
        exec(definitions, scope)
        scope["relay_files"] = lambda: proof[2:5]
        with patch("subprocess.run", side_effect=run), patch("pathlib.Path.exists", return_value=False):
            exec("bridges = " + checks, scope)
            proof[0]["NeedDaemonReload"] = "yes"
            with self.assertRaisesRegex(RuntimeError, "Unverified"):
                exec("bridges = " + checks, scope)


class RelayObservationTests(unittest.IsolatedAsyncioTestCase):
    def test_only_protected_root_files_supply_proof(self):
        from pathlib import Path
        from types import SimpleNamespace

        assets = ROOT / "modules/tsw_windows_wsl/access"
        contents = {
            "/run/tsw566-n26-https/table": b"1",
            "/etc/systemd/system/tsw566-n26-https.service": (assets / "https.service").read_bytes(),
            "/usr/local/lib/tsw566-n26-https.py": (assets / "https.py").read_bytes(),
        }
        runtime = "/run/tsw566-n26-https"
        overrides = {}

        def metadata(path):
            name = str(path)
            mode = 0o100600 if name in contents else 0o40700 if name == runtime else 0o40755
            fields = dict(st_uid=0, st_mode=mode, st_nlink=1)
            fields.update(overrides.get(name, {}))
            return SimpleNamespace(**fields)

        with (patch.object(Path, "lstat", metadata),
              patch.object(Path, "read_bytes", lambda path: contents[str(path)])):
            self.assertEqual(wsl_relay.relay_files(), ("1", WslRelay.unit, WslRelay.script))
            for name, changes in (
                ("/usr/local", {"st_mode": 0o40777}),
                (runtime, {"st_mode": 0o40755}),
                (runtime + "/table", {"st_nlink": 2}),
                ("/usr/local/lib/tsw566-n26-https.py", {"st_uid": 1000}),
                ("/etc/systemd/system/tsw566-n26-https.service", {"st_mode": 0o120777}),
            ):
                overrides = {name: changes}
                with self.subTest(path=name), self.assertRaises(RuntimeError):
                    wsl_relay.relay_files()

    async def test_real_observer_routes_privileged_reads_and_rechecks_identity(self):
        proof = evidence()
        snapshot = nft_fixture()
        snapshot["nftables"].extend(proof[-1]["nftables"])
        service = "\n".join(f"{key}={value}" for key, value in proof[0].items())
        route = '[{"dev":"eth0","gateway":"192.0.2.1"}]'
        address = '[{"addr_info":[{"family":"inet","local":"192.0.2.2","prefixlen":24}]}]'
        reads = ["wsl\n", service, route, address, service, route, address]

        async def privileged(args):
            if args[0] == "python3":
                self.assertEqual(args[1:5], ("-I", "-S", "-B", "-c"))
                self.assertIn("def relay_files()", args[5])
                return json.dumps(proof[2:5])
            self.assertEqual(args, ("nft", "-j", "list", "table", "ip", "tsw566_n26_https"))
            return json.dumps(proof[-1])

        with patch(PACKAGE + ".runtime.privileged", side_effect=privileged):
            with patch(PACKAGE + ".runtime.command", side_effect=reads):
                self.assertEqual(await wsl_relay.project(snapshot), nft_fixture())
            for index, replacement, error in (
                (0, "kvm", RuntimeError),
                (2, route.replace("eth0", "eth1"), RuntimeError),
                (3, "[]", NetworkPreparationFailure),
                (4, service.replace("MainPID=22", "MainPID=23"), RuntimeError),
                (6, address.replace("192.0.2.2", "192.0.2.3"), RuntimeError),
            ):
                changed = reads.copy()
                changed[index] = replacement
                with (self.subTest(index=index), patch(PACKAGE + ".runtime.command", side_effect=changed),
                      self.assertRaises(error)):
                    await wsl_relay.project(snapshot)

    async def test_malformed_snapshot_fails_before_privileged_read(self):
        with patch(PACKAGE + ".runtime.privileged") as read:
            for snapshot in (None, {}, {"nftables": [{}]}, {"nftables": [{"table": {}, "rule": {}}]}):
                with self.assertRaises(NetworkPreparationFailure):
                    await wsl_relay.project(snapshot)
            read.assert_not_awaited()

    def test_malformed_live_table_never_counts_as_proof(self):
        for change in (
            lambda rows: rows[0]["table"].update(handle=True),
            lambda rows: rows[3]["rule"]["expr"][4]["counter"].update(bytes=-1),
            lambda rows: rows.append({"chain": {"table": "foreign"}}),
        ):
            proof = evidence()
            change(proof[-1]["nftables"])
            with self.assertRaises(NetworkPreparationFailure):
                WslRelay.verify(evidence()[-1]["nftables"], proof)
