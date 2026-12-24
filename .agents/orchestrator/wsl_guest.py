"""Verify the explicitly enrolled WSL2 guest through the existing Windows adapters."""

import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from checkout import clean_checkout
from native_windows import SHELL
from targets import Binding, Denied, Enrollment, Target, resolve


@dataclass(frozen=True, repr=False)
class Profile:
    registration_digest: str
    parent: str
    distribution: str
    user: str
    repository: str

    def validate(self) -> None:
        if (not re.fullmatch("[0-9a-f]{64}", self.registration_digest)
                or not re.fullmatch("[0-9a-f]{64}", self.parent)
                or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", self.distribution)
                or not re.fullmatch("[a-z_][a-z0-9_-]{0,31}", self.user) or self.user == "root"
                or not re.fullmatch(r"/home/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-][A-Za-z0-9_. -]*(?<! ))+",
                                    self.repository)):
            raise Denied("INVALID_GUEST_PROFILE")


@dataclass(frozen=True)
class Report:
    candidate: str
    exit_code: int
    target: Target = Target.GUEST
    parent: Target = Target.WINDOWS
    profile: str = "named-wsl2"
    command: str = "Test-TswGuestCheckout"

    @property
    def verified(self) -> bool:
        return self.exit_code == 0


# Private values arrive on stdin. The product verifies Linux identity, ext4,
# clean revision, package paths, reviewed bindings and a correlated bridge event.
PROBE = r"""
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (!$IsWindows) { exit 2 }
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
$module = './modules/tsw_windows_wsl'
. "$module/session_registration.ps1"
. "$module/checkpoint.ps1"
. "$module/setup_adapters.ps1"
$target = @{ Distro = $request.distribution; LinuxUser = $request.user; Repository = $request.repository }
function Assert-ReviewedGuest {
    if ((Get-TswWindowsRevision) -cne $request.candidate) { throw 'revision' }
    $id = Get-TswRegistrationId $target.Distro
    $digest = [Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($id))
    if ([Convert]::ToHexString($digest).ToLowerInvariant() -cne $request.registration_digest) {
        throw 'registration'
    }
    if (!(Test-TswRunningGuest $target)) { throw 'stopped' }
}
Assert-ReviewedGuest
& "$module/windows_session.ps1" -Distro $target.Distro | Out-Null
Assert-ReviewedGuest
if (!(Test-TswGuestCheckout $target $request.candidate)) { exit 1 }
Assert-ReviewedGuest
exit 0
"""


def run(root: Path, candidate: str, host: Enrollment, profile: Profile, *,
        authorized: bool, fresh_installation: str) -> Report:
    if authorized is not True or fresh_installation != candidate:
        raise Denied("FRESH_AUTHORIZED_DEPLOYMENT_REQUIRED")
    if sys.platform != "win32":
        raise Denied("NATIVE_WINDOWS_REQUIRED")
    profile.validate()
    resolve(host, Target.WINDOWS, frozenset({"wsl2"}))
    if host.approved(Target.WINDOWS) != Binding(profile.parent):
        raise Denied("PARENT_MISMATCH")
    clean_checkout(root, candidate)
    try:
        process = subprocess.run(
            (*SHELL, "-Command", PROBE), cwd=root,
            input=json.dumps({**asdict(profile), "candidate": candidate}).encode(),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=160, check=False,
        )
    except subprocess.TimeoutExpired:
        raise Denied("TIMEOUT_RECONCILE") from None
    except OSError:
        raise Denied("POWERSHELL_UNAVAILABLE") from None
    clean_checkout(root, candidate)
    return Report(candidate, process.returncode)
