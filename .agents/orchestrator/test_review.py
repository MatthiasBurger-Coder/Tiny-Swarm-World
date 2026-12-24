import unittest
from dataclasses import replace

from review import Finding, Question, Role, Target, Vote, submit


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.shared = Question("candidate-a", "Can recovery resume?", frozenset(Target), "v1")
        self.routine = replace(self.shared, contexts=frozenset({Target.LINUX}))
        self.four = tuple(Finding(role, f"fixture-{role}", "example", "covered", Vote.AGREE)
                          for role in (Role.REQUIREMENTS, Role.TESTER, Role.DEVELOPER, Role.ARCHITECT))
        self.user = Finding(Role.USER, "fixture-user", "task", "recovery observed", Vote.AGREE)

    def test_shared_recovery_one_record(self):
        record = submit(self.shared, self.four + (self.user,), "gate")
        self.assertEqual(record.rule, "R4")
        self.assertEqual(record.scope.contexts, frozenset(Target))
        self.assertEqual(len(record.findings), 5)
        self.assertEqual(record.next_owner, "gate")
        self.assertEqual(record.decision, "RETURN_TO_GATE")

    def test_missing_perspective_holds_question(self):
        record = submit(self.shared, self.four, "owner")
        self.assertEqual(record.decision, "BLOCKED")
        self.assertIn(self.shared.question, record.open_questions)
        self.assertIn("key-user: UNAVAILABLE", record.open_questions)
        self.assertEqual(record.findings, self.four)

    def test_high_risk_material_and_conditional_ui(self):
        for scope in (replace(self.routine, high_risk=True), replace(self.routine, material=True),
                      replace(self.routine, console=True)):
            self.assertEqual(submit(scope, self.four, "owner").decision, "BLOCKED")

    def test_objections_and_vetoes_are_preserved(self):
        for vote in (Vote.OBJECT, Vote.CANNOT_ASSESS, Vote.UNAVAILABLE):
            finding = replace(self.user, vote=vote, reason="unresolved")
            record = submit(self.shared, self.four + (finding,), "owner", vetoes=("hold",))
            self.assertIn("hold", record.open_questions)
            self.assertIn(f"key-user: {vote} unresolved", record.open_questions)
            self.assertEqual(record.decision, "BLOCKED")

    def test_routine_reuse_only_on_equivalent_scope(self):
        record = submit(self.routine, self.four, "gate")
        self.assertEqual(record.rule, "R5")
        self.assertEqual(record.decision, "RETURN_TO_GATE")
        self.assertEqual(submit(self.routine, (), "gate", prior=record), record)
        for changed in (self.shared, replace(self.routine, candidate="b"),
                        replace(self.routine, evidence_revision="v2")):
            with self.assertRaises(ValueError):
                submit(changed, (), "gate", prior=record)

    def test_empty_source_or_duplicate_contribution(self):
        missing = replace(self.user, source="")
        self.assertTrue(submit(self.shared, self.four + (missing,), "gate").open_questions)
        with self.assertRaises(ValueError):
            submit(self.routine, self.four * 2, "gate")


if __name__ == "__main__":
    unittest.main()
