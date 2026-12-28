"""Check the live stdio transport after Windows verifies the current logon."""
import re
import sys

from . import experimental, stages


def verify(logon: str) -> bool:
    return re.fullmatch(r"[1-9][0-9]*-[1-9][0-9]*", logon) is not None and experimental.inspect_bridge()


if __name__ == "__main__":
    try:
        stages.qualify(sys.argv[1])
        stages.workspace.verify_packages()
        if not verify(sys.argv[2]):
            raise ValueError("Invalid live session")
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        sys.exit("Session inventory unavailable")
    print("inventory-verified", file=sys.stderr)
