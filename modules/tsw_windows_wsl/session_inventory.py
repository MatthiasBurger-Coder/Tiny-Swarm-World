"""Verify the fixed Windows inventory in the session path only."""
import json
from pathlib import Path
import re
import sys
import time

from . import experimental, stages

PROOF = Path("/mnt/c/ProgramData/TinySwarmWorld/SessionInventory/result.json")


def verify(proof: dict, logon: str) -> bool:
    started = proof["Started"]
    inventory = proof["Inventory"]
    return (
        re.fullmatch(r"[1-9][0-9]*-[1-9][0-9]*", logon) is not None
        and proof["Logon"] == logon
        and type(started) is int and 0 <= time.time() - started <= 120
        and inventory["schema_version"] == 1
        and bool(inventory["fingerprint"])
        and experimental.inspect_bridge(inventory)
        and 0 <= time.time() - started <= 120
    )


if __name__ == "__main__":
    try:
        stages.qualify(sys.argv[1])
        stages.workspace.verify_packages()
        if PROOF.resolve(strict=True) != PROOF or PROOF.stat().st_size > 8192:
            raise ValueError("Unexpected inventory file")
        if not verify(json.loads(PROOF.read_bytes()), sys.argv[2]):
            raise ValueError("Invalid inventory")
    except (OSError, ValueError, RuntimeError, KeyError, TypeError):
        sys.exit("Session inventory unavailable")
    print("inventory-verified", file=sys.stderr)
