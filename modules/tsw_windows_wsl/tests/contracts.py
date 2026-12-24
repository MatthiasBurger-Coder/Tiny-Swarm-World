"""Run the required WSL adapter suites without publishing guest or test output."""
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

import modules.tsw_core.src  # noqa: F401
from modules.tsw_windows_wsl.access_runtime import PIP, WHEELS


SUITES = (
    "access_runtime", "wsl_access", "entry", "experimental", "session_services",
    "recovery", "stages", "workspace", "classic_projection", "update", "diagnostics",
    "scenario_suite", "acceptance",
)


def main() -> int:
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    counts = {}
    skipped = {}
    failed = []
    for name in SUITES:
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            suite = unittest.defaultTestLoader.loadTestsFromName(f"{__package__}.test_{name}")
            result = unittest.TextTestRunner(stream=sys.stderr).run(suite)
        counts[name] = result.testsRun
        for test, reason in result.skipped:
            skipped[test.id()] = (
                reason if reason == "Requires guest python3-cryptography" else "unexpected skip"
            )
        if not result.testsRun or not result.wasSuccessful() or result.skipped or result.expectedFailures:
            failed.append(name)
    print(json.dumps({
        "revision": revision, "tests": counts, "skipped": skipped,
        "failed": failed, "passed": not failed,
    }))
    return int(bool(failed))


if __name__ == "__main__":
    if sys.argv[1:] == ["--access-lock"]:
        for wheel, digest in WHEELS.items():
            if wheel != PIP:
                package, version, _ = wheel.split("-", 2)
                print(f"{package}=={version} --hash=sha256:{digest}")
        sys.exit(0)
    sys.exit(main())
