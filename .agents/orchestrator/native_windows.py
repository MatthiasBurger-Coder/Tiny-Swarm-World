"""Native PowerShell contract adapter. Run inside the enrolled Windows session."""

import hashlib
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from checkout import clean_checkout
from targets import Binding, Denied, Enrollment, Observation, Target, resolve

SHELL = ("pwsh", "-NoProfile", "-NonInteractive")
PREFLIGHT = (*SHELL, "-File", "./setup_wsl.ps1", "-Preflight")
CONTRACTS = (*SHELL, "-Command", """
$ErrorActionPreference = 'Stop'
if (!$IsWindows -or $PSVersionTable.PSVersion -lt [version]'7.3') { exit 2 }
Import-Module Pester -MinimumVersion 5.0 -MaximumVersion 5.999.999 -ErrorAction Stop
$config = New-PesterConfiguration
$config.Run.Path = './modules/tsw_windows_wsl/tests'
$config.Run.PassThru = $true
$config.Output.Verbosity = 'None'
$r = Invoke-Pester -Configuration $config
[ordered]@{
    result = $r.Result.ToString()
    total = $r.TotalCount
    passed = $r.PassedCount
    failed = $r.FailedCount
    skipped = $r.SkippedCount
} | ConvertTo-Json -Compress
""")


@dataclass(frozen=True, repr=False)
class LocalWindows:
    """Read operator-managed enrollment on the destination. Never create it."""

    record: Path

    def approved(self, target: Target) -> Binding | None:
        if target is not Target.WINDOWS or self.record.is_symlink() or not self.record.is_file():
            return None
        return Binding(self.record.read_text(encoding="ascii").strip())

    def observe(self, target: Target) -> Observation:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
            guid = winreg.QueryValueEx(key, "MachineGuid")[0].strip().lower()
        if not guid or sys.platform != "win32":
            raise Denied("NATIVE_WINDOWS_REQUIRED")
        identity = hashlib.sha256(guid.encode("utf-8")).hexdigest()
        tools = set()
        if shutil.which("git"):
            tools.add("git")
        if shutil.which("wsl.exe"):
            tools.add("wsl2")
        probe = _call(self.record.parent, (*SHELL, "-Command", """
if (!$IsWindows -or $PSVersionTable.PSVersion -lt [version]'7.3') { exit 2 }
if (Get-Module -ListAvailable Pester | Where-Object { $_.Version.Major -eq 5 }) { exit 0 }
exit 3
"""))
        if probe.returncode in (0, 3):
            tools.add("powershell")
        if probe.returncode == 0:
            tools.add("pester5")
        return Observation(Target.WINDOWS, Binding(identity), frozenset(tools), local=True)


@dataclass(frozen=True)
class Report:
    candidate: str
    exit_code: int
    total: int
    passed: int
    failed: int
    skipped: int
    verified: bool
    preflight_exit: int | None
    target: Target = Target.WINDOWS
    guest: str = "PENDING"


def evaluate(candidate: str, code: int, payload: str, preflight: int | None) -> Report:
    try:
        data = json.loads(payload)
        counts = tuple(data[key] for key in ("total", "passed", "failed", "skipped"))
        if any(type(value) is not int or value < 0 for value in counts):
            raise ValueError
        total, passed, failed, skipped = counts
        verified = (code == 0 and data["result"] == "Passed" and passed > 0
                    and total == passed and not failed and not skipped and preflight in (None, 0))
    except (ValueError, KeyError, TypeError):
        raise Denied("INVALID_PESTER_REPORT") from None
    return Report(candidate, code, total, passed, failed, skipped, verified, preflight)


def _call(root: Path, command: tuple[str, ...]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, cwd=root, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              check=False, timeout=600, encoding="utf-8")
    except subprocess.TimeoutExpired:
        raise Denied("TIMEOUT_RECONCILE") from None
    except (OSError, UnicodeError):
        raise Denied("POWERSHELL_UNAVAILABLE") from None


def run(root: Path, candidate: str, enrollment: Enrollment, *, authorized: bool,
        fresh_installation: str, preflight: bool = False) -> Report:
    """The coordinator supplies the independently confirmed fresh deployment revision."""
    if authorized is not True or fresh_installation != candidate:
        raise Denied("FRESH_AUTHORIZED_DEPLOYMENT_REQUIRED")
    if sys.platform != "win32":
        raise Denied("NATIVE_WINDOWS_REQUIRED")
    resolve(enrollment, Target.WINDOWS, frozenset({"pester5"}))
    clean_checkout(root, candidate)
    status = None
    if preflight:
        status = _call(root, PREFLIGHT).returncode
        if status != 0:
            return Report(candidate, status, 0, 0, 0, 0, False, status)
        clean_checkout(root, candidate)
    result = _call(root, CONTRACTS)
    clean_checkout(root, candidate)
    return evaluate(candidate, result.returncode, result.stdout, status)
