import unittest
from dataclasses import replace

from recovery import Fault, Finding, replan, triage
from review import Finding as Contribution, Question, Role, Vote, submit
from trace_matrix import Check, Criterion, Plan, Target


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        scope = Criterion("AC1", "r1", "contract", frozenset({Target.LINUX}))
        row = Check("T1", "AC1", "r1", "contract", Target.LINUX, "check", "ok", "T1.md", "tester")
        self.plan = Plan("a" * 40, (scope,), (row,))
        self.finding = Finding(Fault.PRODUCT, "contract mismatch", "failure.md", "invalid value",
                               "confirmed", "fixture/defect-1", "reject invalid value")

    def test_reproduced_contract_failure(self):
        record = triage(self.plan, "T1", self.finding)
        self.assertEqual(record.finding, self.finding)
        self.assertIn("#576", record.route.action)
        self.assertEqual(record.command, "check")
        self.assertIn("Senior Tester", record.route.owner)
        with self.assertRaises(ValueError):
            triage(self.plan, "T1", replace(self.finding, defect=""))

    def test_replacement_invalidates_prior_candidate(self):
        failure = triage(self.plan, "T1", self.finding)
        newer = replace(self.plan, candidate="b" * 40)
        question = Question(newer.candidate, "repair?", frozenset({Target.LINUX}), "r2")
        findings = tuple(Contribution(role, "fixture", "review", "covered", Vote.AGREE)
                         for role in (Role.REQUIREMENTS, Role.TESTER, Role.DEVELOPER, Role.ARCHITECT))
        review = submit(question, findings, "gate")
        result = replan(failure, newer, review)
        self.assertEqual(result.previous, self.plan.candidate)
        self.assertEqual(result.pending, ("T1",))
        self.assertEqual(result.plan.candidate, newer.candidate)
        with self.assertRaises(ValueError):
            replan(failure, self.plan, review)
        with self.assertRaises(ValueError):
            replan(failure, newer, submit(question, (), "gate"))

    def test_cannot_drop_failed_windows_observation(self):
        scope = replace(self.plan.criteria[0], targets=frozenset({Target.LINUX, Target.WINDOWS}))
        windows = replace(self.plan.checks[0], row_id="T2", target=Target.WINDOWS, source="LIVE")
        prior = replace(self.plan, criteria=(scope,), checks=self.plan.checks + (windows,))
        failure = triage(prior, "T2", self.finding)
        question = Question("b" * 40, "repair?", scope.targets, "r2")
        findings = tuple(Contribution(role, "fixture", "review", "covered", Vote.AGREE)
                         for role in Role)
        review = submit(question, findings, "gate")
        ci = replace(prior, checks=self.plan.checks + (replace(windows, source="CI"),))
        for reduced in (self.plan, ci):
            with self.assertRaisesRegex(ValueError, "mandatory criterion"):
                replan(failure, replace(reduced, candidate=question.candidate), review)

    def test_routing_and_holds(self):
        for fault in Fault:
            record = triage(self.plan, "T1", replace(self.finding, fault=fault))
            if fault is Fault.INSTALLATION:
                self.assertIn("#574", record.route.action)
            if fault is Fault.CONSENT:
                self.assertEqual(record.route.error_type, "LIVE_CONSENT_MISSING")
            with self.assertRaises(ValueError):
                record.retry("c" * 32, authorized=False, reconciled=True)
            with self.assertRaises(ValueError):
                record.retry("c" * 32, authorized=True, reconciled=False)

    def test_inconclusive_cause_cannot_retry(self):
        finding = replace(self.finding, fault=Fault.INFRASTRUCTURE, confidence="inconclusive")
        record = triage(self.plan, "T1", finding)
        self.assertEqual(record.route.owner, "Root Architect")
        with self.assertRaises(ValueError):
            record.retry("c" * 32, authorized=True, reconciled=True)

    def test_exhaustion_preserves_history(self):
        record = triage(self.plan, "T1", replace(self.finding, fault=Fault.INFRASTRUCTURE))
        for letter in "abc":
            record = record.retry(letter * 32, authorized=True, reconciled=True)
        self.assertEqual(len(record.attempts), 3)
        with self.assertRaisesRegex(ValueError, "Root Architect"):
            record.retry("d" * 32, authorized=True, reconciled=True)


if __name__ == "__main__":
    unittest.main()
