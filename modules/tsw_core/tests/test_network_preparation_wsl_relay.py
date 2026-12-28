"""The standard firewall policy applies unchanged to the stdio transport."""
import hashlib
import unittest
from unittest.mock import patch

from modules.tsw_core.tests.test_network_preparation import BRIDGE, PACKAGE, nft_fixture
from tiny_swarm_world.application.ports.network_preparation import NetworkPreparationFailure
from tiny_swarm_world.infrastructure.adapters.network_preparation import firewall_inventory
from tiny_swarm_world.infrastructure.adapters.network_preparation.persistence_guard import render_guard

SAVED = "*filter\n:INPUT ACCEPT [0:0]\n:OUTPUT ACCEPT [0:0]\n:FORWARD ACCEPT [0:0]\nCOMMIT\n"


class StdioFirewallTests(unittest.IsolatedAsyncioTestCase):
    def test_native_guard_unchanged(self):
        native = render_guard((BRIDGE,), False, absent=True)
        self.assertEqual(hashlib.sha256(native.encode()).hexdigest(),
                         "f3015b9d4e70536f30cd43781ea33a8d979b0af32db6aae0ec521d3aa6bbe901")

    async def test_legacy_relay_has_no_firewall_exemption(self):
        snapshot = nft_fixture()
        snapshot["nftables"].append({"chain": {"family": "ip", "table": "tsw566_n26_https", "hook": "input"}})
        with (patch.object(firewall_inventory, "ufw_status", return_value="Status: absent"),
              patch(PACKAGE + ".runtime.command", return_value="nf_tables"),
              patch(PACKAGE + ".runtime.json_command", return_value=snapshot),
              patch(PACKAGE + ".runtime.privileged", return_value=SAVED)):
            with self.assertRaisesRegex(NetworkPreparationFailure, "Unrecognized native"):
                await firewall_inventory.inventory((BRIDGE,))
