"""Optional trust of the selected ingress CA in the current user's NSS database."""

from __future__ import annotations

import hashlib
import os
import shlex
import stat
import sys
from pathlib import Path

from tiny_swarm_world.infrastructure.process import ProcessRunnerError, SubprocessProcessRunner

BROWSER_TRUST_GUIDE = (
    "documentation/handbook/03-user-guide/user_guide/manual-host-steps.md"
    "#chrome-and-chromium-trust-on-native-ubuntu"
)
_CERTUTIL = Path("/usr/bin/certutil")
_NICKNAME = "Tiny Swarm World local ingress CA"
_TRUST = "C,,"


def _database(home: Path) -> Path | None:
    legacy = home / ".pki/nssdb"
    data_home = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    directory = legacy if legacy.is_dir() else data_home / "pki/nssdb"
    if directory.is_absolute() and (directory / "cert9.db").is_file():
        return directory
    return None


def _database_identity(database: Path) -> tuple[tuple[int, int], ...]:
    identity = []
    for path in (database, database / "cert9.db", database / "key4.db"):
        info = path.lstat()
        expected_type = stat.S_ISDIR if path == database else stat.S_ISREG
        if not expected_type(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise ValueError("NSS database must be owned and writable only by the current user.")
        identity.append((info.st_dev, info.st_ino))
    return tuple(identity)


def _entry(command: tuple[str, ...], runner: SubprocessProcessRunner) -> tuple[bytes, str] | None:
    listing = runner.run_text((*command, "-L"), check=True).stdout
    matches = [
        columns[1] for line in listing.splitlines()
        if len(columns := line.rsplit(maxsplit=1)) == 2 and columns[0].strip() == _NICKNAME
    ]
    if not matches:
        return None
    if len(matches) != 1:
        raise ValueError("The NSS entry is ambiguous.")
    data = runner.run_bytes((*command, "-L", "-n", _NICKNAME, "-r"), check=True).stdout
    return data, matches[0]


def _report_entry(entry: tuple[bytes, str] | None, certificate: bytes, command: tuple[str, ...]) -> None:
    if entry != (certificate, _TRUST):
        print(f"Chrome trust unverified. The NSS entry differs in certificate or trust. See {BROWSER_TRUST_GUIDE}.")
        return
    print(f"Chrome NSS entry verified with {_TRUST}. Restart the browser and verify HTTPS before signing in.")
    print("Compare the stored certificate fingerprint with the SHA-256 shown above:")
    print(shlex.join((*command, "-L", "-n", _NICKNAME, "-a")) + " | /usr/bin/openssl x509 -noout -fingerprint -sha256")
    print("To remove this entry after confirming the fingerprint, run:")
    print(shlex.join((*command, "-D", "-n", _NICKNAME)))


def _in_user_terminal() -> bool:
    return os.geteuid() != 0 and sys.stdin.isatty() and sys.stdout.isatty()


def _manual_import(reason: str, ca_path: Path) -> None:
    print(f"Chrome trust: {reason}")
    print(f"Open chrome://settings/certificates in the browser you use. Compare the SHA-256 fingerprint "
          f"of {str(ca_path)!r}, then import the public CA under Authorities for website trust. "
          f"Restart the browser and verify HTTPS. See {BROWSER_TRUST_GUIDE}.")


def offer_browser_trust(ca_path: Path, certificate: bytes) -> None:
    fingerprint = hashlib.sha256(certificate).digest().hex(":").upper()
    print(f"Public ingress CA {str(ca_path)!r} (SHA-256 {fingerprint}).", flush=True)
    if not _in_user_terminal():
        _manual_import("interactive import requires an ordinary user in a terminal.", ca_path)
        return
    if not os.access(_CERTUTIL, os.X_OK):
        _manual_import("certutil is unavailable. Ubuntu provides it in libnss3-tools.", ca_path)
        return
    home = Path.home()
    database = _database(home)
    if database is None:
        _manual_import("existing NSS database unavailable.", ca_path)
        return
    command = (str(_CERTUTIL), "-d", f"sql:{database}")
    runner = SubprocessProcessRunner(default_timeout_seconds=5)
    try:
        _offer_import(certificate, home, database, command, runner)
    except (OSError, ValueError, ProcessRunnerError):
        _manual_import("NSS import or verification could not complete.", ca_path)


def _offer_import(
    certificate: bytes, home: Path, database: Path,
    command: tuple[str, ...], runner: SubprocessProcessRunner,
) -> None:
    identity = _database_identity(database)
    print(f"Chrome/Chromium NSS database candidate {str(database)!r}.")
    existing = _entry(command, runner)
    if existing is not None:
        _report_entry(existing, certificate, command)
        return
    print("Check that this is the NSS database your browser uses. If it uses another database, "
          "skip and use its certificate manager. Close the browser before importing.")
    print("Type yes to confirm this database and trust the CA for HTTPS, or press Enter to skip: ",
          end="", flush=True)
    if sys.stdin.readline().rstrip("\n") != "yes":
        print(f"Chrome trust skipped. See {BROWSER_TRUST_GUIDE} to import later.")
        return
    if _database(home) != database or _database_identity(database) != identity:
        raise ValueError("NSS database changed after consent.")
    existing = _entry(command, runner)
    if existing is None:
        # certutil streams its default stdin. An explicit -i expects a sized file.
        runner.run_bytes((*command, "-A", "-n", _NICKNAME, "-t", _TRUST), input=certificate, check=True)
        existing = _entry(command, runner)
    _report_entry(existing, certificate, command)
