import json
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

import wsl_guest as adapter
from targets import Binding, Denied, Observation, Target


class GuestTests(unittest.TestCase):
    def setUp(self):
        self.sha = "a" * 40
        self.profile = adapter.Profile("b" * 64, "c" * 64, "selected", "operator", "/home/operator/repo")
        self.host = Mock()
        self.host.approved.return_value = Binding(self.profile.parent)
        self.host.observe.return_value = Observation(
            Target.WINDOWS, Binding(self.profile.parent), frozenset({"git", "powershell", "wsl2"}),
            local=True,
        )
        for name, value in (("sys.platform", "win32"), ("clean_checkout", Mock()),
                            ("subprocess.run", Mock())):
            context = patch("wsl_guest." + name, value)
            context.start()
            self.addCleanup(context.stop)

    def invoke(self):
        return adapter.run(Path.cwd(), self.sha, self.host, self.profile,
                           authorized=True, fresh_installation=self.sha)

    def test_selected_guest_and_revision(self):
        adapter.subprocess.run.return_value.returncode = 0
        result = self.invoke()
        self.assertTrue(result.verified)
        self.assertEqual((result.target, result.parent), (Target.GUEST, Target.WINDOWS))
        self.assertEqual(result.candidate, self.sha)
        self.assertNotIn("selected", repr(result))
        call = adapter.subprocess.run.call_args
        request = json.loads(call.kwargs["input"])
        self.assertEqual(request["candidate"], self.sha)
        self.assertEqual(request["distribution"], "selected")
        script = call.args[0][-1]
        for guard in ("Get-TswRegistrationId", "Test-TswRunningGuest", "windows_session.ps1"):
            self.assertLess(script.index(guard), script.index("Test-TswGuestCheckout"))
        self.assertNotIn("-Apply", script)

    def test_stopped_or_unrelated_default_does_not_retry(self):
        adapter.subprocess.run.return_value.returncode = 1
        self.assertFalse(self.invoke().verified)
        adapter.subprocess.run.assert_called_once()
        self.assertNotIn("Provision", adapter.PROBE)

    def test_missing_name_or_parent(self):
        for profile in (replace(self.profile, distribution=""), replace(self.profile, parent="e" * 64),
                        replace(self.profile, user="root"), replace(self.profile, repository="/home/a/../b")):
            with self.assertRaises(Denied):
                adapter.run(Path.cwd(), self.sha, self.host, profile, authorized=True,
                            fresh_installation=self.sha)
        adapter.subprocess.run.assert_not_called()

    def test_drift_blocks_handoff(self):
        adapter.clean_checkout.side_effect = Denied("CANDIDATE_MISMATCH")
        with self.assertRaises(Denied):
            self.invoke()
        adapter.subprocess.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
