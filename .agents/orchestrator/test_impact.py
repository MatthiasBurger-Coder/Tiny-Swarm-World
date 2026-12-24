import unittest

from impact import Criterion, Scope, Target, classify


class ImpactTests(unittest.TestCase):
    native = ("modules/tsw_native_linux/tests/test_cli.py",)
    criteria = (Criterion("AC1", Scope.NATIVE, False),)

    def test_shared_installer(self):
        for path in ("install.sh", "modules/tsw_core/src/runtime.py",
                     "modules/tsw_native_linux/install.sh"):
            matrix = classify((path,), self.criteria)
            self.assertFalse(matrix.review)
            self.assertEqual([lane.target for lane in matrix.lanes], list(Target))
            self.assertTrue(all(lane.checks and path in lane.reason for lane in matrix.lanes))

    def test_shared_criteria_expand_native_paths(self):
        for scope in (Scope.NETWORK, Scope.SERVICE, Scope.SHARED, Scope.RELEASE):
            matrix = classify(self.native, (Criterion("AC2", scope, True),))
            self.assertTrue(all(lane.checks and "AC2" in lane.reason
                                and lane.live == "LIVE_REQUIRED" for lane in matrix.lanes))

    def test_native_exclusions(self):
        linux, windows, guest = classify(self.native, self.criteria).lanes
        self.assertTrue(linux.checks)
        for excluded in (windows, guest):
            self.assertFalse(excluded.checks)
            self.assertIn("Excluded", excluded.reason)
            self.assertEqual(excluded.live, "LIVE_NOT_APPLICABLE")

    def test_wsl_retains_native_regression(self):
        matrix = classify(self.native + ("setup_wsl.ps1",), (Criterion("AC3", Scope.WSL, True),))
        self.assertFalse(matrix.review)
        self.assertTrue(all(lane.checks for lane in matrix.lanes))
        self.assertIn("regression", matrix.lanes[0].reason)
        self.assertEqual(matrix.lanes[0].live, "LIVE_NOT_APPLICABLE")
        self.assertEqual(matrix.lanes[1].live, "LIVE_REQUIRED")

    def test_unclassified_bootstrap_and_invalid_inputs(self):
        for paths, criteria in (
            (("bootstrap/new.sh",), self.criteria),
            (("modules/tsw_native_linux/tools/bootstrap/new.sh",), self.criteria),
            (("modules/tsw_native_linux/boostrap/new.sh",), self.criteria),
            (("modules/tsw_native_linux/tests/../bootstrap",), self.criteria),
            (self.native, (Criterion("AC4", Scope.UNKNOWN),)),
            (self.native, (Criterion("AC5", Scope.NATIVE),)),
            (self.native, self.criteria * 2),
            ((), ()),
        ):
            matrix = classify(paths, criteria)
            self.assertTrue(matrix.review)
            self.assertTrue(all(lane.checks and lane.live == "REVIEW_REQUIRED"
                                for lane in matrix.lanes))


if __name__ == "__main__":
    unittest.main()
