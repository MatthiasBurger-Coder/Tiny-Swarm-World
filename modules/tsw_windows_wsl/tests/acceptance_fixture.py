"""Use real ephemeral keys where available, otherwise mock only the signature primitive."""
from importlib.util import find_spec
import secrets
from unittest.mock import Mock, patch


HAS_CRYPTO = find_spec("cryptography") is not None


def fixture_signer(case):
    if HAS_CRYPTO:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        return Ed25519PrivateKey.generate()
    # Native CI has no Windows cryptography dependency. No fixture can verify outside this test.
    signer = Mock()
    receipts = {}

    def sign(data):
        token = secrets.token_bytes(64)
        receipts[token] = data
        return token

    signer.sign.side_effect = sign
    verify = patch("modules.tsw_windows_wsl.acceptance_evidence._verify",
                   lambda key, token, data: key is signer.public_key() and receipts.get(token) == data)
    verify.start()
    case.addCleanup(verify.stop)
    return signer
