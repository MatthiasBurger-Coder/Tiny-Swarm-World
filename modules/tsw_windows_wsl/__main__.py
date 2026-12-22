"""Explicit WSL2 entry point for the service-access experiment."""
import os
import sys
from uuid import UUID

from . import workspace


def main(argv: list[str]) -> None:
    check_only = argv == ["--check"]
    live = ["--live", "--approve-live"]
    if not check_only and argv not in (live, [*live, "--recover"]):
        raise SystemExit("Expected --check or --live --approve-live [--recover]")

    # Validate imports in this process, including after interactive approval.
    if os.environ.get("TSW_REPOSITORY_ROOT"):
        workspace.verify_packages()
    from . import experimental

    # Check before the shared CLI can create or resume an installation intent.
    host = experimental.experimental_host(experimental.LiveConsent(False))
    if check_only and (challenge := os.environ.get("TSW_WSL_CHECK_ID")):
        host.check_id = UUID(challenge).hex
    result = host.verify()
    if not result.succeeded or not result.verified:
        raise SystemExit(1)
    if not check_only:
        experimental.main(argv)


if __name__ == "__main__":
    main(sys.argv[1:])
