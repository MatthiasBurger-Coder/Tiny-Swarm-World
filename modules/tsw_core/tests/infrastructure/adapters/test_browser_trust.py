from __future__ import annotations

import hashlib
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from tiny_swarm_world.infrastructure.adapters.installation import browser_trust

_CERTIFICATE = b"fixture DER"
_OTHER_CA = b"different DER"
_NICKNAME = "Tiny Swarm World local ingress CA"
_LISTED = f"{_NICKNAME}    C,,\n"


class BrowserTrustTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.database = self.home / ".local/share/pki/nssdb"
        self._create_database(self.database)
        self.command = ("/usr/bin/certutil", "-d", f"sql:{self.database}")
        self.runner = Mock()

    def _create_database(self, directory: Path) -> None:
        directory.mkdir(parents=True, mode=0o700)
        for name in ("cert9.db", "key4.db"):
            (directory / name).touch(mode=0o600)

    def _offer(self, response: str = "yes\n") -> str:
        stdin = io.StringIO(response)
        with (
            patch.object(browser_trust, "SubprocessProcessRunner", return_value=self.runner),
            patch.object(browser_trust, "Path", wraps=Path) as pathlib,
            patch.object(browser_trust, "_in_user_terminal", return_value=True),
            patch.dict(browser_trust.os.environ, {"XDG_DATA_HOME": ""}),
            patch.object(browser_trust.os, "access", return_value=True),
            patch.object(browser_trust.sys, "stdin", stdin),
            redirect_stdout(io.StringIO()) as output,
        ):
            pathlib.home.return_value = self.home
            browser_trust.offer_browser_trust(self.home / "ca.crt", _CERTIFICATE)
        return output.getvalue()

    def test_fresh_import_checks_fingerprint_and_trust_after_consent(self) -> None:
        self.runner.run_text.side_effect = [Mock(stdout=""), Mock(stdout=""), Mock(stdout=_LISTED)]
        self.runner.run_bytes.side_effect = [Mock(), Mock(stdout=_CERTIFICATE)]
        output = self._offer()
        self.runner.run_bytes.assert_any_call(
            (*self.command, "-A", "-n", _NICKNAME, "-t", "C,,"), input=_CERTIFICATE, check=True,
        )
        self.runner.run_bytes.assert_called_with((*self.command, "-L", "-n", _NICKNAME, "-r"), check=True)
        self.assertIn(hashlib.sha256(_CERTIFICATE).digest().hex(":").upper(), output)
        self.assertIn("Chrome NSS entry verified", output)
        self.assertIn("-D -n", output)

    def test_same_certificate_is_verified_without_writing(self) -> None:
        self.runner.run_text.return_value.stdout = _LISTED
        self.runner.run_bytes.return_value.stdout = _CERTIFICATE
        self.assertIn("Chrome NSS entry verified", self._offer())
        self.runner.run_bytes.assert_called_once_with((*self.command, "-L", "-n", _NICKNAME, "-r"), check=True)

    def test_different_certificate_or_trust_is_preserved(self) -> None:
        for certificate, listing in ((_OTHER_CA, _LISTED), (_CERTIFICATE, f"{_NICKNAME}    ,,\n")):
            with self.subTest(certificate=certificate, listing=listing):
                self.runner.reset_mock()
                self.runner.run_text.return_value.stdout = listing
                self.runner.run_bytes.return_value.stdout = certificate
                output = self._offer()
                self.assertIn("differs in certificate or trust", output)
                self.assertNotIn("-D -n", output)
                self.runner.run_bytes.assert_called_once_with((*self.command, "-L", "-n", _NICKNAME, "-r"), check=True)

    def test_declined_import_leaves_database_untouched(self) -> None:
        self.runner.run_text.return_value.stdout = ""
        self.assertIn("Chrome trust skipped", self._offer("\n"))
        self.runner.run_bytes.assert_not_called()

    def test_new_collision_after_consent_is_preserved(self) -> None:
        self.runner.run_text.side_effect = [Mock(stdout=""), Mock(stdout=_LISTED)]
        self.runner.run_bytes.return_value.stdout = _OTHER_CA
        self.assertIn("differs in certificate or trust", self._offer())
        self.runner.run_bytes.assert_called_once_with((*self.command, "-L", "-n", _NICKNAME, "-r"), check=True)

    def test_missing_database_points_to_manual_steps(self) -> None:
        (self.database / "cert9.db").unlink()
        output = self._offer()
        self.assertIn("existing NSS database unavailable", output)
        self.assertIn(browser_trust.BROWSER_TRUST_GUIDE, output)
        self.runner.run_text.assert_not_called()

    def test_legacy_database_takes_precedence(self) -> None:
        legacy = self.home / ".pki/nssdb"
        self._create_database(legacy)
        self.runner.run_text.return_value.stdout = ""
        self._offer("\n")
        self.runner.run_text.assert_called_once_with(("/usr/bin/certutil", "-d", f"sql:{legacy}", "-L"), check=True)

    def test_xdg_database_used_when_legacy_directory_is_absent(self) -> None:
        data_home = self.home / "custom-data"
        database = data_home / "pki/nssdb"
        self._create_database(database)
        with patch.dict(browser_trust.os.environ, {"XDG_DATA_HOME": str(data_home)}):
            self.assertEqual(browser_trust._database(self.home), database)
            (self.home / ".pki/nssdb").mkdir(parents=True)
            self.assertIsNone(browser_trust._database(self.home))

    def test_missing_certutil_points_to_manual_steps(self) -> None:
        with (
            patch.object(browser_trust, "_in_user_terminal", return_value=True),
            patch.object(browser_trust.os, "access", return_value=False),
            patch.object(browser_trust, "SubprocessProcessRunner") as runner,
            redirect_stdout(io.StringIO()) as output,
        ):
            browser_trust.offer_browser_trust(self.home / "ca.crt", _CERTIFICATE)
        self.assertIn("libnss3-tools", output.getvalue())
        self.assertIn(browser_trust.BROWSER_TRUST_GUIDE, output.getvalue())
        runner.assert_not_called()
