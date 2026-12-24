"""Simulated delivery only. These fixtures never qualify an actual host."""

import json
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from delivery import Effect, Mode, Snapshot, Task, reconcile
from qualification import assess, assess_recovery, rehearsal
from targets import Target
from verdicts import Observation, Run


class QualificationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        now = datetime.now(timezone.utc)
        self.first = Run("1" * 32, "a" * 40, now, now)
        self.second = replace(self.first, run_id="2" * 32, candidate="b" * 40)
        self.catalogue = {f"{t}.json": str(i) * 64 for i, t in enumerate(Target)}
        self.effects = []

    def reports(self, run):
        return tuple(
            Observation(row.row_id, row.criterion, row.revision, run.run_id, run.candidate,
                        row.target, row.command, row.source, "PASSED", 0, run.started,
                        row.evidence_ref, self.catalogue[row.evidence_ref])
            for row in rehearsal(run.candidate).checks
        )

    def observe(self):
        return self.snapshot

    def apply(self, effect, expected):
        self.assertEqual(self.snapshot.task, expected)
        self.effects.append(effect)
        self.snapshot = replace(self.snapshot, state="MERGED", integrated=True,
                                merge="c" * 40, closed=False)

    def decision(self, run, reports):
        task = Task("fixture/project", 613, 1, "test/task", run.candidate, "d" * 40)
        verdict = assess(task.head, run, reports, self.catalogue)
        self.snapshot = Snapshot(task, "MERGEABLE", True, True, "VERIFIED", verdict.qualified)
        status = reconcile(task, Mode.AUTO, frozenset({Effect.MERGE}), self,
                           self.root / run.run_id, self.root / "tree")
        return status, verdict.gaps

    def test_failed_lane_and_fresh_recovery(self):
        linux, windows, guest = self.reports(self.first)
        failed = (linux, replace(windows, status="FAILED"), guest)
        status, gaps = self.decision(self.first, failed)
        self.assertEqual(status, "GATES_UNVERIFIED")
        self.assertEqual(gaps, ("native-windows/native-windows: NOT_PASSED",))
        fresh = self.reports(self.second)
        stale = (linux, *fresh[1:])
        self.assertEqual(self.decision(self.second, stale)[0], "GATES_UNVERIFIED")
        self.assertFalse(self.effects)
        self.assertEqual(self.decision(self.second, fresh), ("COMPLETE", ()))
        self.assertEqual(self.effects, [Effect.MERGE])
        original = self.root / self.first.run_id / "delivery-613-1.json"
        self.assertEqual(json.loads(original.read_bytes())["status"], "GATES_UNVERIFIED")

    def test_hosted_or_simulated_only(self):
        for source in ("CI", "SIMULATED"):
            reports = tuple(replace(item, source=source) for item in self.reports(self.first))
            status, gaps = self.decision(self.first, reports)
            self.assertEqual(status, "GATES_UNVERIFIED")
            self.assertCountEqual(gaps, [f"{t}/{t}: SOURCE_MISMATCH" for t in Target])
        self.assertFalse(self.effects)

    def test_repair_on_original_candidate_cannot_release_hold(self):
        for run in (replace(self.second, candidate=self.first.candidate),
                    replace(self.second, run_id=self.first.run_id)):
            with self.assertRaises(ValueError):
                assess_recovery(self.first, run.candidate, run, self.reports(run), self.catalogue)
        verdict = assess_recovery(self.first, self.second.candidate, self.second,
                                  self.reports(self.second), self.catalogue)
        self.assertTrue(verdict.qualified)
