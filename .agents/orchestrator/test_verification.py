"""Run with python3 -B .agents/orchestrator/test_verification.py."""

import unittest

from verification import Kind, Requirement, Result, Stage, blockers, preflight


class StageDecisions(unittest.TestCase):
    def setUp(self):
        self.build = Requirement("build", Stage.CHECKPOINT, Kind.LOCAL)
        self.ci = Requirement("CI", Stage.MERGE, Kind.EXTERNAL)
        self.plan = (self.build, self.ci)
        self.grants = frozenset({"build", "CI"})
        self.results = {"build": Result("LOCAL_VERIFIED", "build.log"),
                        "CI": Result("EXTERNAL_GATE_PENDING")}

    def decide(self, stage, plan=None):
        return blockers(stage, self.plan if plan is None else plan, self.grants, self.results)

    def test_passing_checkpoint_with_pending_pr(self):
        self.assertEqual(self.decide(Stage.CHECKPOINT), {})
        self.assertEqual(self.decide(Stage.MERGE), {"CI": "EXTERNAL_GATE_PENDING"})
        self.results["CI"] = Result("EXTERNAL_GATE_VERIFIED", "check/42")
        self.assertEqual(self.decide(Stage.MERGE), {})

    def test_live_consent_before_dispatch(self):
        install = Requirement("install", Stage.CANDIDATE, Kind.LIVE)
        self.assertEqual(preflight(install, self.grants), "LIVE_CONSENT_MISSING")
        self.results["install"] = Result("LIVE_VERIFIED", "previous")
        self.assertEqual(self.decide(Stage.CANDIDATE, self.plan + (install,)),
                         {"install": "LIVE_CONSENT_MISSING"})

    def test_pre_commit_authorization_is_separate(self):
        lint = Requirement("lint", Stage.PRE_COMMIT, Kind.LOCAL)
        self.assertEqual(self.decide(Stage.PRE_COMMIT, (lint,) + self.plan),
                         {"lint": "LOCAL_AUTHORIZATION_MISSING"})

    def test_missing_evidence_and_mismatched_state(self):
        for result in (None, Result("LOCAL_VERIFIED"), Result("LOCAL_VERIFIED", " ")):
            self.results["build"] = result
            self.assertEqual(self.decide(Stage.CHECKPOINT), {"build": "LOCAL_EVIDENCE_MISSING"})
        self.results["build"] = Result("LIVE_VERIFIED", "receipt")
        self.assertEqual(self.decide(Stage.MERGE)["build"], "LOCAL_INVALID_STATE")

    def test_advisory_and_mandatory_report(self):
        report = Requirement("Q11", Stage.CHECKPOINT, Kind.LOCAL)
        self.assertEqual(self.decide(Stage.CHECKPOINT, (self.build, report)), {})
        mandatory = Requirement("Q11", Stage.CHECKPOINT, Kind.LOCAL, mandatory_report=True)
        self.grants |= {"Q11"}
        self.assertEqual(self.decide(Stage.CHECKPOINT, (self.build, mandatory)),
                         {"Q11": "LOCAL_EVIDENCE_MISSING"})

    def test_failed_or_unplanned_checkpoint(self):
        self.results["build"] = Result("LOCAL_FAILED", "build.log")
        self.assertEqual(self.decide(Stage.CHECKPOINT), {"build": "LOCAL_FAILED"})
        self.assertEqual(self.decide(Stage.CHECKPOINT, ()), {"D8": "NO_REQUIRED_CHECKS"})
        with self.assertRaises(ValueError):
            self.decide(Stage.CHECKPOINT, self.plan * 2)


if __name__ == "__main__":
    unittest.main()
