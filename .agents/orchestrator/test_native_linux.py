import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import native_linux as adapter
from targets import Denied


class LinuxTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.git("init", "-q")
        self.script = self.root / adapter.GATE
        self.script.parent.mkdir(parents=True)
        self.script.write_text("print('Ran 4 tests in 0.1s\\nOK (skipped=1)')")
        self.git("add", adapter.GATE)
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-qm", "fixture")
        self.sha = self.git("rev-parse", "HEAD").strip()

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True)

    @patch("native_linux.resolve")
    def test_clean_candidate(self, verify):
        report = adapter.run(self.root, self.sha, "quality", authorized=True)
        verify.assert_called_once()
        self.assertEqual(report.candidate, self.sha)
        self.assertEqual(report.command, ("python3", adapter.GATE, "quality"))
        self.assertEqual((report.exit_code, report.tests, report.skipped), (0, 4, 1))
        self.assertTrue(report.passed)

    @patch("native_linux._execute")
    @patch("native_linux.resolve")
    def test_dirty_and_mismatched_refuse_without_repair(self, verify, execute):
        with self.assertRaisesRegex(Denied, "CANDIDATE_MISMATCH"):
            adapter.run(self.root, "a" * 40, "test", authorized=True)
        self.script.write_text("local edits")
        with self.assertRaisesRegex(Denied, "DIRTY_CHECKOUT"):
            adapter.run(self.root, self.sha, "test", authorized=True)
        self.assertEqual(self.script.read_text(), "local edits")
        execute.assert_not_called()

    @patch("native_linux._execute")
    @patch("native_linux.platform.release", return_value="Linux-microsoft-WSL2")
    @patch("native_linux.LocalLinux.approved", return_value=adapter.Binding("fixture"))
    def test_guest_is_rejected(self, approved, release, execute):
        with self.assertRaises(Denied):
            adapter.run(self.root, self.sha, "quality", authorized=True)
        execute.assert_not_called()

    @patch("native_linux._execute")
    def test_authorization_and_command_scope(self, execute):
        for gate, granted in (("quality", False), ("deploy", True)):
            with self.assertRaises(Denied):
                adapter.run(self.root, self.sha, gate, authorized=granted)
        execute.assert_not_called()

    @patch("native_linux.resolve")
    def test_failure_retains_counts_and_redacts_output(self, verify):
        with patch("native_linux._execute", return_value=(
            1, b"private text\nRan 1 test in 1s\nRan 12 tests in 1s\nFAILED (errors=1, skipped=2)"
        )):
            report = adapter.run(self.root, self.sha, "quality", authorized=True)
        self.assertEqual((report.exit_code, report.tests, report.skipped), (1, 12, 2))
        self.assertFalse(report.passed)
        self.assertNotIn("private", repr(report))


if __name__ == "__main__":
    unittest.main()
