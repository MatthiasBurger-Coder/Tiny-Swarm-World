"""Cross-platform handoff tests. No real guest, registry or relay access."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from modules.tsw_windows_wsl import simple_update as adapter


class SimpleUpdateTests(unittest.TestCase):
    def setUp(self):
        self.argv = ["/home/operator/installed", "b" * 40, "-", "-", "none", "update"]
        self.enterContext(patch.dict(os.environ, WSL_DISTRO_NAME="Guest",
                                     TSW_WSL_MANAGEMENT_REVISION="a" * 40, TSW_INFRA_ROOT="/wrong"))
        self.qualify = self.enterContext(patch.object(adapter.stages, "qualify"))
        self.enterContext(patch.object(adapter.workspace, "verify_packages"))
        self.checkout = self.enterContext(patch.object(adapter.workspace, "verify_checkout"))
        self.relay = self.enterContext(patch.object(adapter.update, "verify_relay"))
        self.prepare = self.enterContext(patch.object(adapter.update, "prepare", return_value=("old", "new", [])))
        self.checked = self.enterContext(patch.object(adapter.update, "run_checked"))
        self.cli = self.enterContext(patch("tiny_swarm_world.__main__.cli"))
        self.stdout = self.enterContext(redirect_stdout(StringIO()))

    def test_check_uses_verified_installation_without_privileged_observations(self):
        adapter.main([*self.argv, "--check", "--json"])
        self.qualify.assert_called_once_with("a" * 40)
        self.checkout.assert_called_once_with(Path(self.argv[0]), "b" * 40, upgrade_source=False)
        self.assertEqual(os.environ["TSW_REPOSITORY_ROOT"], self.argv[0])
        self.assertNotIn("TSW_INFRA_ROOT", os.environ)
        self.cli.assert_called_once_with(["update", "--check", "--json"])
        self.relay.assert_not_called()
        self.assertEqual(self.stdout.getvalue(), "")

    def test_only_historical_tree_uses_archived_evidence_exception(self):
        pin = adapter.workspace.ARCHIVED_EVIDENCE_REVISION
        adapter.main([self.argv[0], pin, *self.argv[2:], "--check"])
        self.checkout.assert_called_once_with(Path(self.argv[0]), pin, upgrade_source=True)

    def test_invalid_binding_and_missing_relay_consent_block_before_mutation(self):
        for args in (["--all", "--live"], ["--live", "--approve-live"], ["jenkins", "--live"]):
            with self.assertRaises(SystemExit):
                adapter.main([*self.argv, *args])
        self.stdout.seek(0)
        self.stdout.truncate()
        self.qualify.side_effect = ValueError("private-marker")
        with self.assertRaises(SystemExit):
            adapter.main([*self.argv, "--check", "--json"])
        self.assertEqual(json.loads(self.stdout.getvalue())["status"], "blocked")
        self.assertNotIn("private-marker", self.stdout.getvalue())
        self.relay.assert_not_called()
        self.cli.assert_not_called()
        self.checked.assert_not_called()

    def test_handoff_keeps_approved_product_pin_session_and_explicit_recovery(self):
        args = [*self.argv[:2], "c" * 40, "d" * 64, "approved", "update", "--live", "--recover"]
        adapter.main(args)
        request = self.prepare.call_args.args[0]
        self.assertEqual(request.target, args[2])
        self.assertTrue(request.resume and request.apply)
        self.checked.assert_called_once_with(["update", "--to", "new", "--live", "--recover"],
                                             "Guest", self.relay.return_value, (Path(args[0]), args[3]))
        with self.assertRaises(SystemExit):
            adapter.main([*args, "--to", "other"])
        self.checked.assert_called_once()

    def test_live_batch_preserves_cli_consent_and_guest_exit(self):
        args = [*self.argv[:4], "approved", "update", "--all", "--live", "--approve-live"]
        self.checked.side_effect = SystemExit(3)
        with self.assertRaises(SystemExit) as failure:
            adapter.main(args)
        self.assertEqual(failure.exception.code, 3)
        self.checked.assert_called_once_with(args[5:], "Guest", self.relay.return_value, None)
        self.prepare.assert_not_called()
