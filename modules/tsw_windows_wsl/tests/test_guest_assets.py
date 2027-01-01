"""Offline checks for approved WSL guest assets."""
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from modules.tsw_windows_wsl import guest_assets as assets


class GuestAssetsTests(unittest.TestCase):
    def setUp(self):
        self.check = Mock()
        self.version = self.enterContext(patch.object(assets, "inspect_guest"))
        self.empty = self.enterContext(patch.object(assets, "check_empty_daemon"))
        self.image = self.enterContext(patch.object(assets, "import_image"))

    def test_existing_assets_need_no_changes(self):
        self.version.return_value = ("7.8", True)
        assets.ensure(self.check)
        self.image.assert_not_called()
        self.check.assert_called_once()

    def test_recheck_each_boundary(self):
        self.image.side_effect = lambda check: check()
        self.version.side_effect = [("7.8", False)] * 2 + [("7.8", True)]
        assets.ensure(self.check)
        self.image.assert_called_once()

    def test_inventory_drift_while_downloading_image_stops_import(self):
        self.version.return_value = ("7.8", False)
        self.empty.side_effect = [None, SystemExit("new volume")]
        self.image.side_effect = lambda check: check()
        with self.assertRaisesRegex(SystemExit, "new volume"):
            assets.ensure(self.check)


class AssetChecks(unittest.TestCase):
    def test_inventory_rejects_mixed_versions_foreign_alias_and_existing_workloads(self):
        self.enterContext(patch.dict(assets.os.environ, WSL_DISTRO_NAME="TSW-Ubuntu"))
        self.enterContext(patch.object(assets.platform, "machine", return_value="x86_64"))
        self.enterContext(patch.object(assets.platform, "freedesktop_os_release",
                                      return_value={"ID": "ubuntu", "VERSION_ID": "24.04"}))
        cli = self.enterContext(patch.object(assets, "incus"))
        cli.return_value = "Client version: 7.8\nServer version: 7.7"
        with self.assertRaisesRegex(SystemExit, "7.8 required"):
            assets.inspect_guest()
        cli.return_value = "Client version: 7.8\nServer version: 7.8"
        with patch.object(assets, "inventory") as inventory:
            inventory.side_effect = [["/1.0/projects/default"], ["workload"]]
            with self.assertRaisesRegex(SystemExit, "workloads"):
                assets.inspect_guest()
            inventory.side_effect = [["/1.0/projects/default"], [], [{"name": assets.ALIAS, "target": "other"}]]
            with self.assertRaisesRegex(SystemExit, "alias"):
                assets.inspect_guest()
            inventory.return_value = []
            inventory.side_effect = None
            cli.return_value = '{"environment":{"server_clustered":false,"project":"default"}}'
            with self.assertRaisesRegex(SystemExit, "profiles"):
                assets.check_empty_daemon()

    def test_independent_refusals_do_not_download(self):
        with patch("builtins.input", return_value="no"), patch.object(assets, "download") as download:
            with self.assertRaises(SystemExit) as stopped:
                assets.import_image(Mock())
            self.assertEqual(stopped.exception.code, 130)
            download.assert_not_called()

    def test_corrupt_archive_stops_before_use(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(assets, "build_opener") as opener:
            opener.return_value.open.return_value = io.BytesIO(b"bad")
            with self.assertRaisesRegex(SystemExit, "Checksum"):
                assets.download("https://example.invalid", Path(tmp) / "asset", "a" * 64)

    def test_image_verifies_combined_fingerprint_before_import(self):
        with (patch("builtins.input", return_value="yes"), patch.object(assets, "incus") as cli,
              patch.object(assets, "download", side_effect=lambda url, path, digest: path.write_bytes(b"x"))):
            with self.assertRaisesRegex(SystemExit, "fingerprint"):
                assets.import_image(Mock())
            cli.assert_not_called()
            with patch.object(assets, "IMAGE", hashlib.sha256(b"xx").hexdigest()):
                assets.import_image(Mock())
            self.assertEqual(cli.call_args.args[-2:], ("--alias", assets.ALIAS))
