"""Package source policy and redacted diagnostics for Python bootstrap."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlsplit

from tiny_swarm_world.application.ports.installation import InstallerError
from tiny_swarm_world.infrastructure.process.runner import run_process


INDEX_OVERRIDE = "TSW_BOOTSTRAP_PYTHON_INDEX"
RETRY = (
    "Check the configured mirror and rerun preparation, or explicitly select a trusted HTTPS "
    f"index with {INDEX_OVERRIDE}. See the manual host preparation guide. "
    "For guided setup, rerun ./setup_linux.sh --resume with the same profile and venv."
)
_HASH_FAILURE = "do not match the hashes from the requirements file"
_MISSING = "no matching distribution found for"
_TRANSPORT = re.compile(
    r"(?im)^[ \t]*(?:could not fetch url .*?(?:"
    r"\b(?:[45]\d\d) (?:client|server) error|connection error|timed out|"
    r"ssl certificate|proxyerror|too many \d{3} error responses)"
    r"|error:[ \t]+(?:http error [45]\d\d\b|incomplete-download\b)"
    r"|(?:pip\._vendor\.)?(?:requests|urllib3)\.exceptions\."
    r"(?:\w*(?:Connection|Timeout|SSLError|ProxyError|RetryError|ChunkedEncodingError|ProtocolError)\w*):)"
)
_ABSENT_PAGE = re.compile(r"\b(?:404|410) client error\b", re.IGNORECASE)


class PythonPackageError(InstallerError):
    """Public bootstrap diagnostic containing only product-owned text."""


def pip_environment(env: Mapping[str, str]) -> dict[str, str]:
    if INDEX_OVERRIDE not in env:
        return dict(env)
    index = env[INDEX_OVERRIDE]
    try:
        source = urlsplit(index)
        source.port  # Also reject malformed or out-of-range ports.
        if (
            source.scheme == "https"
            and source.hostname
            and source.username is None
            and not re.search(r"[?#\\\s\x00-\x1f\x7f]", index)
        ):
            selected = {name: value for name, value in env.items() if not name.startswith("PIP_")}
            selected.update(PIP_CONFIG_FILE=os.devnull, PIP_INDEX_URL=index)
            return selected
    except ValueError:
        pass
    raise PythonPackageError(f"{INDEX_OVERRIDE} requires a trusted HTTPS index URL without credentials, query or fragment.")


def install_locked_packages(venv_python: Path, env: Mapping[str, str], *, timeout: float) -> None:
    command = [
        venv_python.as_posix(), "-m", "pip", "install",
        "--disable-pip-version-check", "--no-input", "--no-color", "-vv",
        "--require-hashes", "-r", "requirements.lock", "-r", "requirements.build.lock",
    ]
    try:
        completed = run_process(
            command, env={**env, "PIP_QUIET": "0"}, timeout=timeout, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace",
        )
    except subprocess.TimeoutExpired:
        raise PythonPackageError(f"Python package installation timed out after {timeout:g}s. {RETRY}") from None
    if completed.returncode:
        raise _locked_install_failure(completed.stdout or "")


def _locked_install_failure(output: str) -> PythonPackageError:
    output = output.lower()
    if _HASH_FAILURE in output:
        return PythonPackageError("Python package hash verification failed. Verify the trusted release locks and index artifacts before resuming.")
    if any(not _ABSENT_PAGE.search(match.group()) for match in _TRANSPORT.finditer(output)):
        return PythonPackageError(f"Python package source transport failed. {RETRY}")
    if _MISSING in output:
        return PythonPackageError(f"The configured Python package sources did not provide a compatible locked distribution. {RETRY}")
    return PythonPackageError(f"Installing the locked Python packages failed. {RETRY}")
