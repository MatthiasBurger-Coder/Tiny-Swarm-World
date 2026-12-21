"""Validate the local managed issuer. Export public material only."""
import base64
import datetime
import hashlib
import json
import os
from pathlib import Path
import socket
import ssl
import tempfile

import cryptography
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(cert):
    return cert.fingerprint(hashes.SHA256()).hex()


def private_directory(path):
    require(path.is_absolute() and path.resolve() == path and path.is_dir()
            and path.stat().st_uid == os.getuid() and path.stat().st_mode & 0o077 == 0,
            "Expected a private owner-only directory")


def owned(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.getuid()
            and path.stat().st_mode & 0o022 == 0, "Missing or unsafe issuer file")
    return path.read_bytes()


def certificates(root, expected):
    require(int(cryptography.__version__.split(".")[0]) >= 42, "Guest python3-cryptography 42+ required")
    private_directory(root)
    ca = x509.load_pem_x509_certificate(owned(root / "ca.crt"))
    leaf = x509.load_pem_x509_certificate(owned(root / "tls.crt"))
    require(digest(ca) == expected, "CA fingerprint mismatch")
    require(owned(root / "ca.crt") == owned(root / "ca-bundle.pem"), "Unexpected CA bundle")
    ca.verify_directly_issued_by(ca)
    leaf.verify_directly_issued_by(ca)
    constraints = ca.extensions.get_extension_for_class(x509.BasicConstraints).value
    require(constraints.ca and constraints.path_length == 0
            and ca.extensions.get_extension_for_class(x509.KeyUsage).value.crl_sign,
            "Expected a dedicated CRL-signing root")
    context = ssl.create_default_context(cadata=ca.public_bytes(serialization.Encoding.PEM).decode())
    with socket.create_connection(("127.0.0.1", 443), timeout=5) as raw:
        with context.wrap_socket(raw, server_hostname="portainer.tsw.local") as conn:
            require(hashlib.sha256(conn.getpeercert(binary_form=True)).hexdigest() == digest(leaf),
                    "Served leaf differs from managed state")
    return ca, leaf


def check_crl(ca, leaf, crl, now):
    require(crl.issuer == ca.subject and crl.is_signature_valid(ca.public_key()), "Wrong CRL issuer")
    require(crl.next_update_utc is not None and crl.last_update_utc <= now < crl.next_update_utc <= ca.not_valid_after_utc,
            "CRL validity requires operator review")
    require(crl.get_revoked_certificate_by_serial_number(leaf.serial_number) is None,
            "The deployed leaf is revoked")
    require(crl.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier).value.key_identifier
            == ca.extensions.get_extension_for_class(x509.SubjectKeyIdentifier).value.digest,
            "CRL authority identifier mismatch")


def read_crl(state, ca, leaf, now):
    private_directory(state)
    record = json.loads(owned(state / "ledger.json"))
    number = record["crl_number"]
    require(type(number) is int and number > 0 and record["ca_sha256"] == digest(ca)
            and record["leaf_sha256"] == digest(leaf)
            and record["leaf_serial"] == format(leaf.serial_number, "X"), "Issuer ledger changed")
    data = owned(state / f"{number}.crl")
    crl = x509.load_der_x509_crl(data)
    check_crl(ca, leaf, crl, now)
    require(hashlib.sha256(data).hexdigest() == record["crl_sha256"]
            and crl.extensions.get_extension_for_class(x509.CRLNumber).value.crl_number == number
            and datetime.datetime.fromisoformat(record["next_update"]) == crl.next_update_utc
            and sorted(format(item.serial_number, "X") for item in crl) == sorted(record["revoked"]),
            "CRL does not match the ledger")
    return data


def initialize(root, ca, leaf, now):
    # Only for a newly issued, dedicated fixture after explicit issuer attestation.
    require({item.name for item in root.iterdir()} ==
            {"ca.crt", "ca-bundle.pem", "ca.key", "tls.crt", "tls.key"}, "Review existing TLS history")
    path = root / "ca.key"
    require(path.stat().st_mode & 0o077 == 0, "Unsafe CA key permissions")
    key = serialization.load_pem_private_key(owned(path), password=None)
    require(key.public_key().public_numbers() == ca.public_key().public_numbers(), "CA key mismatch")
    crl = (x509.CertificateRevocationListBuilder().issuer_name(ca.subject)
           .last_update(now - datetime.timedelta(seconds=30)).next_update(ca.not_valid_after_utc)
           .add_extension(x509.CRLNumber(1), critical=False)
           .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()), critical=False)
           .sign(key, hashes.SHA256()))
    check_crl(ca, leaf, crl, now)
    data = crl.public_bytes(serialization.Encoding.DER)
    record = dict(ca_sha256=digest(ca), leaf_sha256=digest(leaf), leaf_serial=format(leaf.serial_number, "X"),
                  crl_number=1, crl_sha256=hashlib.sha256(data).hexdigest(),
                  next_update=crl.next_update_utc.isoformat(), revoked=[],
                  source="Operator confirmed exclusive test CA, no previous CRLs or revocations")
    with tempfile.TemporaryDirectory(dir=root) as staging:
        temp = Path(staging)
        (temp / "1.crl").write_bytes(data)
        (temp / "1.pem").write_bytes(crl.public_bytes(serialization.Encoding.PEM))
        (temp / "ledger.json").write_text(json.dumps(record, indent=2) + "\n")
        for filename in ("1.crl", "1.pem", "ledger.json"):
            (temp / filename).chmod(0o600)
        read_crl(temp, ca, leaf, now)
        require(not os.path.lexists(root / "revocation"), "Existing CRL state")
        temp.rename(root / "revocation")


def public_bundle(root, expected, initialize_crl=False):
    ca, leaf = certificates(root, expected)
    state = root / "revocation"
    now = datetime.datetime.now(datetime.timezone.utc)
    if not os.path.lexists(state):
        require(initialize_crl, "No issuer ledger. Explicit first-CRL approval required")
        initialize(root, ca, leaf, now)
    data = read_crl(state, ca, leaf, now)
    return dict(ca=base64.b64encode(ca.public_bytes(serialization.Encoding.DER)).decode(),
                leaf_sha256=digest(leaf), crl=base64.b64encode(data).decode(),
                crl_sha256=hashlib.sha256(data).hexdigest(),
                expires=x509.load_der_x509_crl(data).next_update_utc.isoformat())
