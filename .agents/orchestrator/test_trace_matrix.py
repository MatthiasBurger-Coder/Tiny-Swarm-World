import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from trace_matrix import Check, Criterion, Plan, Target


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.scope = Criterion("AC1", "r2", "recover", frozenset({Target.LINUX, Target.WINDOWS}))
        self.linux = Check("T1", "AC1", "r2", "recover", Target.LINUX, "check-linux",
                           "restored", "results/T1", "tester")
        self.windows = replace(self.linux, row_id="T2", target=Target.WINDOWS,
                               command="check-windows", evidence_ref="results/T2")
        self.plan = Plan("candidate", (self.scope,), (self.linux, self.windows))

    def test_two_host_recovery(self):
        self.assertEqual(self.plan.uncovered(), ())
        self.assertEqual([row.criterion for row in self.plan.checks], ["AC1", "AC1"])

    def test_missing_and_partial_matrix(self):
        empty = replace(self.plan, checks=())
        self.assertEqual(len(empty.uncovered()), 2)
        partial = replace(self.plan, checks=(self.linux,))
        self.assertEqual(partial.uncovered(), ("AC1@r2: recover [native-windows]",))

    def test_invalid_and_stale_checks(self):
        for change in (dict(owner=" "), dict(expected=""), dict(revision="r1"),
                       dict(row_id="T1"), dict(scenario="other"), dict(target=Target.GUEST)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "AC1"):
                replace(self.plan, checks=(self.linux, replace(self.windows, **change))).uncovered()

    def test_durable_handoff_and_containment(self):
        with tempfile.TemporaryDirectory() as parent:
            dest = Path(parent) / "evidence" / "issue-1"
            with tempfile.TemporaryDirectory(dir=parent) as work:
                tree = Path(work)
                with self.assertRaises(ValueError):
                    self.plan.handoff(tree / "issue-1", tree)
                file = replace(self.plan, checks=()).handoff(dest, tree)
                self.assertEqual(len(json.loads(file.read_text())["uncovered"]), 2)
                self.plan.handoff(dest, tree)
            saved = json.loads(file.read_text())
            self.assertEqual(saved["uncovered"], [])
            self.assertEqual(saved["checks"][1]["criterion"], "AC1")
            self.assertEqual(saved["checks"][1]["target"], "native-windows")


if __name__ == "__main__":
    unittest.main()
