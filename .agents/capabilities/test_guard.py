"""Exercise the template profile against a disposable candidate and the pinned source."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import resolver


class GuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.target = Path(temp.name)
        self.profile = self.target / ".agents/capabilities"
        self.profile.mkdir(parents=True)
        self.env = dict(os.environ, PCG_TARGET=str(self.target), PCG_BIN=str(resolver.HERE))
        self.env["PATH"] = str(resolver.HERE) + os.pathsep + os.environ["PATH"]
        self.runner = Path(os.environ["PCG_ROOT"]) / "guards/run-guard.sh"
        resolver.git(self.target, "init", "-q")
        (self.profile / "lock.json").write_bytes(resolver.LOCK.read_bytes())

    def candidate(self, **fields):
        data = {"entry": "guidelines/rules.manifest.json", **fields}
        (self.profile / "pcg.json").write_text(json.dumps(data))
        resolver.git(self.target, "add", ".")
        resolver.git(self.target, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                     "commit", "-qm", "fixture")

    def report(self, code, text=False):
        result = subprocess.run(
            ["sh", str(self.runner)] + ([] if text else ["--report-json"]),
            capture_output=True, env=self.env, check=False,
        )
        self.assertEqual(result.returncode, code)
        self.assertFalse(result.stderr)
        self.assertNotIn(b"PCG_FIXTURE_", result.stdout)
        return result.stdout

    def test_paired_cases(self):
        self.candidate()
        clean = self.report(0)
        self.assertEqual(clean, self.report(0))
        self.assertIn(clean, self.report(0, text=True))
        self.assertEqual(json.loads(clean)["decision"], "READY")
        for fields, rule, reason in [
            ({"entry": "missing"}, "ASSETS", "INCOMPLETE"),
            ({"sample": "PCG_FIXTURE_" + "REDACTED_ONLY"}, "SEC-01", "VIOLATION"),
        ]:
            with self.subTest(rule=rule):
                self.candidate(**fields)
                blocked = json.loads(self.report(1))
                self.assertEqual(blocked["decision"], "BLOCKED")
                failures = [(c["rule"], c["reason"]) for c in blocked["checks"] if c["status"] == "FAIL"]
                self.assertEqual(failures, [(rule, reason)])
                if rule == "ASSETS":
                    check = next(c for c in blocked["checks"] if c["rule"] == rule)
                    self.assertEqual(check["path"], ".agents/capabilities/pcg.json#entry")
                    self.assertEqual(check["findings"][0]["expected"], "guidelines/rules.manifest.json")
                self.candidate()
                self.report(0)


if __name__ == "__main__":
    unittest.main()
