"""Use real disposable Linux files and isolate guest commands and capacity."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from modules.tsw_windows_wsl import workspace as ws


class WorkspaceTests(unittest.TestCase):
    revision = "a" * 40

    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.home / "checkout"
        self.state = self.root / ".tiny-swarm-world"
        self.enterContext(patch.object(ws, "operator_home", return_value=self.home))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.command = self.enterContext(patch.object(ws, "command", side_effect=self.guest))
        self.copy = self.enterContext(patch.object(ws, "copy_bundle"))
        self.head = self.revision
        self.dirty = ""
        self.tracked = ""
        self.ignored = True

    def guest(self, executable, *args, **kwargs):
        if executable == "/usr/bin/findmnt":
            return "ext4"
        if args[0] == "init":
            args[-1].mkdir(mode=0o700)
            (args[-1] / ".git").mkdir(mode=0o700)
            return ""
        if "list-heads" in args:
            return self.revision + " HEAD"
        if "bundle" in args or "checkout" in args:
            return ""
        if "rev-parse" in args:
            return str(args[2]) if args[-1] == "--show-toplevel" else self.head
        if "check-ignore" in args:
            return args[-1] if self.ignored else ""
        if "ls-files" in args:
            return self.tracked
        self.assertIn("status", args)
        return self.dirty

    def stage(self):
        ws.stage(self.root, self.revision, 1, "Windows checkout/HEAD.bundle", "b" * 64)

    def test_stage_then_reuse_private_linux_checkout(self):
        self.stage()
        self.stage()
        self.copy.assert_called_once()
        self.assertEqual(self.copy.call_args.args[0], "Windows checkout/HEAD.bundle")
        imports = [call.args for call in self.command.call_args_list if "unbundle" in call.args]
        self.assertEqual(len(imports), 1)
        self.assertEqual(imports[0][-1], self.copy.call_args.args[1])
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o700)
        self.assertEqual(list(self.home.rglob(".tsw-probe-*")), [])

    def test_wrong_revision_discarded_and_dirty_checkout_preserved(self):
        self.head = "b" * 40
        with self.assertRaisesRegex(ws.WorkspaceError, "revision"):
            self.stage()
        self.assertEqual(list(self.home.iterdir()), [])
        self.head = self.revision
        self.stage()
        self.dirty = "?? sensitive-name"
        with self.assertRaisesRegex(ws.WorkspaceError, "^Dirty guest checkout$"):
            self.stage()
        self.assertTrue(self.state.exists())

    def test_only_observe_head_after_root_matches(self):
        self.stage()
        self.command.side_effect = ["ext4", "ext4", "/different"]
        with self.assertRaisesRegex(ws.WorkspaceError, "root mismatch"):
            ws.verify_checkout(self.root, self.revision)
        self.command.side_effect = ["ext4", "ext4", str(self.root), "b" * 40]
        with self.assertRaises(ws.CheckoutRevisionMismatch) as mismatch:
            ws.verify_checkout(self.root, self.revision)
        self.assertEqual(mismatch.exception.observed, "b" * 40)
        self.assertNotIn("b" * 40, str(mismatch.exception))

    def test_reject_windows_mount_and_foreign_owner_before_probe(self):
        with patch.object(ws, "probe") as probe:
            with self.assertRaises(ws.WorkspaceError):
                ws.stage(Path("/mnt/d/repo"), self.revision, 1, "source", "b" * 64)
            with patch.object(os, "geteuid", return_value=self.home.stat().st_uid + 1):
                with self.assertRaisesRegex(ws.WorkspaceError, "owner"):
                    self.stage()
            self.command.side_effect = None
            self.command.return_value = "9p"
            with self.assertRaisesRegex(ws.WorkspaceError, "ext4"):
                self.stage()
            probe.assert_not_called()

    def test_tracked_or_unignored_state_blocks_publication(self):
        for self.tracked, self.ignored in ((".tiny-swarm-world/file", True), ("", False)):
            with self.assertRaisesRegex(ws.WorkspaceError, "exclusion"):
                self.stage()
            self.assertFalse(self.root.exists())

    def test_only_upgrade_source_accepts_pinned_archived_evidence(self):
        self.stage()
        self.head = "346f4a43dbdc43380e7bc703ab185bc06746965b"
        tree = "0a83cb5ff8a0e9f8de6ea0003cd440d4c10d8b1f"
        extra = ""
        ignored = True

        def historical(*args):
            if args[-1] == "HEAD:.tiny-swarm":
                return tree
            if "ls-files" in args and ".tiny-swarm" in args:
                if args[-1] == ":(exclude).tiny-swarm/evidence/":
                    return extra
                return ".tiny-swarm/evidence/357/report.md"
            if args[-1] == ".tiny-swarm/":
                return args[-1] if ignored and "--no-index" in args else ""
            return self.guest(*args)

        self.command.side_effect = historical
        with self.assertRaises(ws.WorkspaceError):
            ws.verify_checkout(self.root, self.head)
        ws.verify_checkout(self.root, self.head, upgrade_source=True)
        original_tree, original_head = tree, self.head
        for field in ("extra", "ignored", "tree", "revision", "state", "dirty"):
            with self.subTest(field=field), self.assertRaises(ws.WorkspaceError):
                tree, self.head = original_tree, original_head
                self.tracked = self.dirty = ""
                extra = ".tiny-swarm/credentials" if field == "extra" else ""
                ignored = field != "ignored"
                if field == "tree":
                    tree = "f" * 40
                if field == "revision":
                    self.head = "e" * 40
                if field == "state":
                    self.tracked = ".tiny-swarm-world/live"
                if field == "dirty":
                    self.dirty = "M tracked"
                ws.verify_checkout(self.root, self.head, upgrade_source=True)

    def test_redirected_state_and_tls_are_never_written(self):
        with self.assertRaisesRegex(ws.WorkspaceError, "TLS"):
            ws.check_tls(self.home / "missing/../../outside")
        self.root.mkdir(mode=0o700)
        self.state.symlink_to("/mnt/d")
        with self.assertRaises((OSError, ws.WorkspaceError)):
            ws.check_state(self.root)
        with patch.dict(os.environ, {"XDG_STATE_HOME": str(self.state)}):
            with self.assertRaises((OSError, ws.WorkspaceError)):
                ws.check_tls(ws.tls_root())
        with patch.dict(os.environ, {"TSW_LOCAL_TLS_STATE_ROOT": "/mnt/d/tls"}):
            with self.assertRaises(ws.WorkspaceError):
                ws.check_tls(ws.tls_root())

    def test_read_only_storage_and_insufficient_space(self):
        with patch.object(ws.tempfile, "NamedTemporaryFile", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                self.stage()
        with self.assertRaisesRegex(ws.WorkspaceError, "space"):
            ws.probe(self.home, 2**80)
        self.assertEqual(list(self.home.iterdir()), [])

    def test_cleanup_after_ineffective_permissions_and_write_failure(self):
        with patch.object(os, "fchmod", side_effect=lambda fd, mode: os.chmod(fd, 0o644)):
            with self.assertRaisesRegex(ws.WorkspaceError, "permissions"):
                ws.probe(self.home)
        with patch.object(os, "fsync", side_effect=OSError):
            with self.assertRaises(OSError):
                ws.probe(self.home)
        self.assertEqual(list(self.home.iterdir()), [])


class BundleTransferTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.source = self.home / "Windows checkout"
        self.bundle = self.home / "Windows staging.bundle"
        self.target = self.home / "Linux checkout"
        self.enterContext(patch.object(ws, "operator_home", return_value=self.home))
        self.enterContext(patch.object(ws, "tls_root", return_value=self.home))
        command = ws.command

        def guest(executable, *args, **kwargs):
            if executable == "/usr/bin/findmnt":
                return "ext4"
            if executable == "/usr/bin/wslpath":
                return str(self.bundle)
            return command(executable, *args, **kwargs)

        self.enterContext(patch.object(ws, "command", side_effect=guest))
        git = ("/usr/bin/git", "-C", self.source)
        command("/usr/bin/git", "init", "-q", self.source)
        (self.source / ".gitignore").write_text(".tiny-swarm-world/\n.tiny-swarm/\n")
        command(*git, "add", ".gitignore")
        command(*git, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "test")
        self.pin = command(*git, "rev-parse", "HEAD")
        command(*git, "bundle", "create", "-q", self.bundle, "HEAD")
        self.digest = sha256(self.bundle.read_bytes()).hexdigest()

    def stage(self, pin=None):
        ws.stage(self.target, pin or self.pin, 1, "Windows staging.bundle", self.digest)

    def test_import_pinned_head_without_source_access_or_dead_remote(self):
        self.source.rename(self.home / "unavailable")
        self.stage()
        self.bundle.unlink()
        self.stage()
        git = ("/usr/bin/git", "-C", self.target)
        self.assertEqual(ws.command(*git, "rev-parse", "HEAD"), self.pin)
        self.assertEqual(ws.command(*git, "remote"), "")
        self.assertEqual(sorted(p.name for p in self.home.iterdir()), ["Linux checkout", "unavailable"])

    def test_wrong_head_corruption_and_bad_format_leave_no_checkout(self):
        with self.assertRaisesRegex(ws.WorkspaceError, "revision"):
            self.stage("b" * 40)
        self.bundle.write_bytes(b"damaged")
        with self.assertRaisesRegex(ws.WorkspaceError, "digest"):
            self.stage()
        self.digest = sha256(self.bundle.read_bytes()).hexdigest()
        with self.assertRaises((subprocess.CalledProcessError, ws.WorkspaceError)):
            self.stage()
        self.assertEqual(set(self.home.iterdir()), {self.source, self.bundle})

    def test_size_and_time_limits_before_import(self):
        with patch.object(ws, "MAX_BUNDLE_BYTES", 1), self.assertRaisesRegex(ws.WorkspaceError, "size"):
            self.stage()
        with patch.object(ws.time, "monotonic", side_effect=[0, 301]), self.assertRaisesRegex(
                ws.WorkspaceError, "timed out"):
            self.stage()
        self.assertEqual(set(self.home.iterdir()), {self.source, self.bundle})
