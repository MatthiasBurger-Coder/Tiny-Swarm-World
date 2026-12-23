"""Run from the repository root with python3 -B .github/test_pcg_proof.py."""

import unittest
from copy import deepcopy

import pcg_proof as proof


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.head = {"ref": "sample", "repo": {"id": 9}, "sha": "a" * 40}
        self.run = {
            "id": 11, "run_attempt": 2, "event": "pull_request",
            "workflow_id": proof.WORKFLOW_ID, "path": proof.CALLER,
            "head_sha": self.head["sha"], "head_branch": self.head["ref"],
            "head_repository": self.head["repo"], "repository": {"full_name": proof.REPO},
            "status": "completed", "conclusion": "success",
            "referenced_workflows": [dict(zip(("path", "sha"), proof.approved_workflow()))],
        }
        self.event = {"repository": self.run["repository"], "workflow_run": deepcopy(self.run)}
        self.job = {
            "name": proof.JOB, "status": "completed", "conclusion": "success",
            "run_id": 11, "run_attempt": 2, "head_sha": self.head["sha"],
            "steps": [{"name": proof.STEP, "status": "completed", "conclusion": "success"}],
        }
        self.pr = {"number": 7, "head": self.head, "state": "open", "base": {"ref": "main"}}
        self.files = [{"filename": ".agents/capabilities/pcg.json"}]
        self.posts = []

    def request(self, path, body=None):
        if body:
            self.assertEqual(path, "statuses/" + "a" * 40)
            self.posts.append(body)
            return {}
        return {
            "actions/runs/11": self.run,
            "pulls?base=main&state=open&per_page=100&page=1": [self.pr],
            "actions/runs/11/attempts/2/jobs?per_page=100": {"total_count": 1, "jobs": [self.job]},
            "pulls/7/files?per_page=100&page=1": self.files,
            "pulls/7": self.pr,
        }[path]

    def verdict(self, state):
        self.posts.clear()
        self.assertEqual(proof.verify(self.event, self.request), int(state == "failure"))
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(self.posts[0]["state"], state)
        self.assertEqual(self.posts[0]["context"], proof.CONTEXT)

    def test_execution_and_recovery(self):
        for result in ("skipped", "neutral", "failure", "cancelled", None):
            self.job["conclusion"] = result
            self.verdict("failure")
        self.job["conclusion"] = "success"
        self.verdict("success")

    def test_step_is_mandatory(self):
        self.job["steps"][0]["conclusion"] = "skipped"
        self.verdict("failure")
        self.job["steps"].clear()
        self.verdict("failure")

    def test_wrong_revision_and_caller(self):
        valid = self.run["referenced_workflows"]
        self.run["referenced_workflows"] = [{"path": valid[0]["path"], "sha": "b" * 40}]
        self.verdict("failure")
        self.run["referenced_workflows"] = []
        self.verdict("failure")
        self.run["referenced_workflows"] = valid
        self.run["workflow_id"] += 1
        self.verdict("failure")

    def test_job_attempt_and_sha(self):
        for key in ("run_id", "run_attempt", "head_sha", "name"):
            previous = self.job[key]
            self.job[key] = "unexpected"
            self.verdict("failure")
            self.job[key] = previous

    def test_protected_files_and_renames(self):
        for path in proof.PROTECTED:
            self.files = [{"filename": path}]
            self.verdict("failure")
            self.files = [{"filename": "other", "previous_filename": path}]
            self.verdict("failure")

    def test_stale_completion_and_head(self):
        self.run["run_attempt"] += 1
        with self.assertRaises(ValueError):
            proof.verify(self.event, self.request)
        self.run["run_attempt"] -= 1
        self.head["sha"] = "b" * 40
        with self.assertRaises(ValueError):
            proof.verify(self.event, self.request)
        self.assertFalse(self.posts)

    def test_rerun_during_validation(self):
        def changed(path, body=None):
            if path == "pulls/7":
                self.run["run_attempt"] += 1
            return self.request(path, body)
        with self.assertRaises(ValueError):
            proof.verify(self.event, changed)
        self.assertFalse(self.posts)

    def test_partial_api_data(self):
        self.job.pop("steps")
        with self.assertRaises(KeyError):
            proof.verify(self.event, self.request)
        self.assertFalse(self.posts)


if __name__ == "__main__":
    unittest.main()
