import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from trace_matrix import Check, Criterion, Plan, Target
from verdicts import Observation, Run, aggregate


class VerdictTests(unittest.TestCase):
    def setUp(self):
        now = datetime.now(timezone.utc)
        self.run = Run("b" * 32, "a" * 40, now - timedelta(minutes=5), now)
        criteria = (Criterion("AC1", "r1", "recover", frozenset(Target)),
                    Criterion("AC2", "r1", "hosted", frozenset({Target.LINUX})))
        rows = tuple(Check(t.value, "AC1", "r1", "recover", t, "verify", "ok",
                           f"reports/{t}.json", "owner", "LIVE") for t in Target)
        ci = Check("ci", "AC2", "r1", "hosted", Target.LINUX, "verify", "ok",
                   "reports/ci.json", "owner", "CI")
        self.plan = Plan(self.run.candidate, criteria, rows + (ci,))
        self.results = tuple(Observation(
            row.row_id, row.criterion, row.revision, self.run.run_id, self.run.candidate,
            row.target, row.command, row.source, "PASSED", 0, now, row.evidence_ref, "f" * 64
        ) for row in self.plan.checks)
        self.reviewed = {item.artifact: item.digest for item in self.results}

    def evaluate(self, items):
        return aggregate(self.plan, self.run, items, self.reviewed)

    def test_all_lanes_linked(self):
        first, second = self.evaluate(self.results)
        self.assertTrue(first.qualified and second.qualified)
        self.assertEqual(len(first.links), 3)
        self.assertIn(("wsl2", "reports/wsl2.json"), first.links)

    def test_stale_guest_despite_ci(self):
        stale = replace(self.results[2], candidate="e" * 40)
        first, second = self.evaluate(self.results[:2] + (stale, self.results[3]))
        self.assertFalse(first.qualified)
        self.assertEqual(first.gaps, ("wsl2/wsl2: STALE_RUN",))
        self.assertTrue(second.qualified)

    def test_conflicting_criterion_revisions(self):
        older = replace(self.plan.criteria[0], revision="prior")
        plan = replace(self.plan, criteria=self.plan.criteria + (older,))
        with self.assertRaisesRegex(ValueError, "conflicting revisions for AC1"):
            aggregate(plan, self.run, self.results, self.reviewed)

    def test_missing_conflicting_and_skipped(self):
        self.assertIn("MISSING", self.evaluate(self.results[1:])[0].gaps[0])
        self.assertIn("CONFLICT", self.evaluate(self.results + self.results[:1])[0].gaps[0])
        for changes in (dict(skips=1), dict(skips=False), dict(status="FAILED"),
                        dict(command="other"), dict(target=Target.GUEST), dict(criterion="AC2"),
                        dict(revision="old"), dict(source="CI"), dict(source="PR"), dict(run_id="old"),
                        dict(observed=self.run.started - timedelta(seconds=1)),
                        dict(observed=self.run.evaluated + timedelta(seconds=1)), dict(digest="0" * 64)):
            with self.subTest(changes=changes):
                items = (replace(self.results[0], **changes),) + self.results[1:]
                self.assertFalse(self.evaluate(items)[0].qualified)

    def test_unsafe_reference_or_missing_review(self):
        for path in ("../escape.json", "https://example.invalid/x?token=private", "/tmp/file.json"):
            row = replace(self.plan.checks[0], evidence_ref=path)
            plan = replace(self.plan, checks=(row,) + self.plan.checks[1:])
            items = (replace(self.results[0], artifact=path),) + self.results[1:]
            verdict = aggregate(plan, self.run, items, self.reviewed | {path: "f" * 64})[0]
            self.assertFalse(verdict.qualified)
            self.assertNotIn(path, repr(verdict))
        self.reviewed.clear()
        self.assertFalse(self.evaluate(self.results)[0].qualified)


if __name__ == "__main__":
    unittest.main()
