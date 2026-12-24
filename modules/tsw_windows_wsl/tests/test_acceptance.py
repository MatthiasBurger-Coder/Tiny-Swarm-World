"""WSL-13 controller contracts. No live side effects."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from modules.tsw_windows_wsl.acceptance_probes import api_data, cluster
from modules.tsw_windows_wsl.acceptance_windows import require_reservation

from modules.tsw_windows_wsl.acceptance import advance, resumed
from modules.tsw_windows_wsl.acceptance_audit import SCENARIOS, audit, qualify


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "result.json"
        self.report = dict(profile="clean", approval="first", run="one", candidate="abc", source="def",
                           guide="rev", rows=[], pending=None)
        self.lab = Mock()
        self.lab.act.return_value = 0
        self.lab.observe.side_effect = lambda name, run, keys: (0, dict.fromkeys(keys, True), False)
        self.current = dict(host="host", boot="1", session="A")

    def step(self):
        return advance(self.path, self.report, self.lab, self.current)

    def test_resume_never_replays_installation(self):
        self.assertEqual(self.step(), 3)
        self.assertEqual(self.step(), 2)
        self.report = json.loads(self.path.read_bytes())
        self.current["session"] = "B"
        self.assertEqual(self.step(), 3)
        self.report = json.loads(self.path.read_bytes())
        self.current.update(session="C", boot="2")
        self.assertEqual(self.step(), 0)
        self.assertEqual([call.args[0] for call in self.lab.act.call_args_list], list(SCENARIOS))
        other = dict(self.report, profile="existing", approval="second", run="two")
        self.assertTrue(qualify(self.report, other))
        self.assertFalse(qualify(self.report, dict(other, candidate="different")))
        self.report["rows"][0]["kind"] = "fixture"
        self.assertFalse(qualify(self.report, other))

    def test_failed_or_repaired_observations_stop_execution(self):
        for facts, repaired in [({}, False), ({"readonly": "true"}, False),
                                ({"readonly": True}, True)]:
            self.report["rows"] = []
            self.lab.observe.side_effect = None
            self.lab.observe.return_value = (0, facts, repaired)
            self.assertEqual(self.step(), 1)
            self.assertEqual(audit(self.report), "FAIL")
            self.assertEqual(self.step(), 1)
            self.assertEqual(len(self.report["rows"]), 1)

    def test_exception_message_never_reaches_disk(self):
        self.lab.act.side_effect = RuntimeError("sensitive-example")
        self.assertEqual(self.step(), 2)
        self.assertNotIn("sensitive-example", self.path.read_text())
        self.assertEqual(self.report["rows"][0]["status"], "BLOCKED")

    def test_reboot_needs_new_session_same_host_and_different_boot(self):
        pending = dict(scenario="reboot", before=self.current)
        for changes in (dict(session="B"), dict(boot="2"), dict(host="other", boot="2", session="B")):
            self.assertFalse(resumed(pending, dict(self.current, **changes)))

    @patch("modules.tsw_windows_wsl.acceptance_probes.docker")
    def test_running_task_without_network_fails(self, docker):
        docker.side_effect = ["Ready Active\n" * 3, "web 1/1", "task",
                              '[{"Status":{"State":"running"},"NetworksAttachments":[]}]']
        result = cluster(dict(user="test", replicas=1, services=["web"]))
        self.assertTrue(result["nodes"])
        self.assertTrue(result["replicas"])
        self.assertFalse(result["networks"])

    @patch("modules.tsw_windows_wsl.acceptance_probes.request")
    def test_public_page_is_not_authenticated_evidence(self, request):
        request.return_value = (200, b"")
        self.assertFalse(api_data({"apis": [{}]}))
        request.assert_called_once_with({}, False)

    @patch("modules.tsw_windows_wsl.acceptance_windows.read")
    def test_only_reserved_plan_can_enter_live_mode(self, read):
        read.return_value = 'pwsh -Plan "lab.json" -Approval approved -ContinueOnly'
        require_reservation("lab.json", "approved")
        with self.assertRaises(ValueError):
            require_reservation("other.json", "approved")
        with self.assertRaises(ValueError):
            require_reservation("lab.json", "changed")
