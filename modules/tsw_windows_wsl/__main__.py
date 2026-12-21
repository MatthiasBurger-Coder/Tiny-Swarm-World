"""Explicit WSL2 entry point for the service-access experiment."""
import sys

from . import experimental


def main(argv: list[str]) -> None:
    check_only = argv == ["--check"]
    live = ["--live", "--approve-live"]
    if not check_only and argv not in (live, [*live, "--recover"]):
        raise SystemExit("Expected --check or --live --approve-live [--recover]")

    # Check before the shared CLI can create or resume an installation intent.
    host = experimental.experimental_host(experimental.LiveConsent(False))
    result = host.verify()
    if not result.succeeded or not result.verified:
        raise SystemExit(1)
    if not check_only:
        experimental.main(argv)


if __name__ == "__main__":
    main(sys.argv[1:])
