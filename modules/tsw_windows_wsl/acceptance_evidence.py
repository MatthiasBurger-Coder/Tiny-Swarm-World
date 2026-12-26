"""Controller trust anchors are provisioned independently of plans and evidence."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re

DOMAIN = b"WSL-13/report/v1\0"


def _trusted(name):
    return (Path.home() / ".config" / "tiny-swarm-world" / name).read_bytes()


def public_key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    return Ed25519PublicKey.from_public_bytes(_trusted("acceptance.pub"))


def signing_key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.from_private_bytes(_trusted("acceptance.key"))
    public_key().verify(key.sign(DOMAIN), DOMAIN)
    return key


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate evidence field")
    return result


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def artifact(row):
    """The embedded observation is addressed by digest, including its run and scenario."""
    return sha256(observation_bytes(row)).hexdigest()


def observation_path(path, row):
    return path.parent / "observations" / (artifact(row) + ".json")


def observation_bytes(row):
    return canonical({k: v for k, v in row.items() if k != "artifact"})


def read_report(path):
    report = json.loads(path.read_bytes(), object_pairs_hook=_unique)
    if not isinstance(report, dict) or not isinstance(report.get("rows"), list):
        raise ValueError("invalid report")
    for row in report["rows"]:
        if not isinstance(row, dict) or row.get("artifact") != artifact(row):
            raise ValueError("invalid observation reference")
        if observation_path(path, row).read_bytes() != observation_bytes(row):
            raise ValueError("changed observation")
    return report


def payload(report):
    return DOMAIN + canonical({k: v for k, v in report.items() if k != "signature"})


def _verify(key, signature, data):
    from cryptography.exceptions import InvalidSignature

    try:
        return key.verify(signature, data) is None
    except InvalidSignature:
        return False


def authenticated(report, key):
    if not isinstance(report, dict) or key is None:
        return False
    signature = report.get("signature")
    if not isinstance(signature, str) or not re.fullmatch("[0-9a-f]{128}", signature):
        return False
    try:
        return _verify(key, bytes.fromhex(signature), payload(report))
    except (ImportError, AttributeError, TypeError, ValueError, RecursionError):
        return False
