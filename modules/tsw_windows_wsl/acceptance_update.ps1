#requires -Version 7.3
param(
    [Parameter(Mandatory)][string]$Plan,
    [Parameter(Mandatory)][string]$Approval,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-f]{32}$')][string]$RunId,
    [Parameter(Mandatory)][ValidateSet('prepare','upgrade','recover_upgrade')][string]$Scenario,
    [ValidateSet('bind','baseline','check','observe')][string]$SessionCheck,
    [switch]$ApplyUpdate,
    [switch]$Repeat,
    [switch]$RecoverUpdate
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($RecoverUpdate -and (!$ApplyUpdate -or $Scenario -cne 'recover_upgrade')) { exit 3 }
if ($SessionCheck -and ($Scenario -eq 'prepare' -or $ApplyUpdate)) { exit 3 }
if (($Repeat -and (!$ApplyUpdate -or $RecoverUpdate)) -or ($Scenario -eq 'prepare' -and $ApplyUpdate)) { exit 3 }
$bytes = [IO.File]::ReadAllBytes($Plan)
if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -ne $Approval) { exit 3 }
$config = [Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json -AsHashtable
. "$PSScriptRoot/setup_adapters.ps1"
. "$PSScriptRoot/acceptance_preflight.ps1"
Set-Location -LiteralPath "$PSScriptRoot/../.."
$phase = if ($SessionCheck) { $SessionCheck } elseif ($Scenario -ceq 'prepare') { 'stage' } elseif ($RecoverUpdate) { 'recover' }
    elseif ($Repeat) { 'repeat' } elseif ($ApplyUpdate) { 'apply' } else { 'preview' }
$guard = 'import sys; from modules.tsw_windows_wsl.scenario_suite import claim_management; claim_management(*sys.argv[1:])'
& python.exe -B -c $guard $Plan $Approval $RunId $Scenario $phase 2>$null
if ($LASTEXITCODE) { exit 3 }
try {
    if ($config.ContainsKey('candidate_directory')) {
        $product = Get-TswAcceptanceProduct $config (Get-Location).Path
        . "$product/modules/tsw_windows_wsl/setup_adapters.ps1"
        . "$product/modules/tsw_windows_wsl/acceptance_preflight.ps1"
    }
    $management = Get-TswAcceptanceManagement $config
    if ($config.ContainsKey('candidate_directory') -and $management -ne (Get-Location).Path) { exit 3 }
} catch [NotSupportedException] {
    exit 3
}
if ($Scenario -ceq 'prepare') {
    $target = @{Distro='TSW-Ubuntu'; LinuxUser=$config.user; Repository=$config.management_repository}
    & "$management/modules/tsw_windows_wsl/stage_workspace.ps1" @target | Out-Null
    if ($LASTEXITCODE) { exit 3 }
    $prepare = @'
set -eu
umask 077
unset PYTHONHOME PYTHONPATH TSW_NATIVE_LINUX_VENV TSW_INFRA_ROOT
export PATH=/usr/bin:/bin PYTHONNOUSERSITE=1
test "$WSL_DISTRO_NAME" = TSW-Ubuntu
test "$(id -un)" = tswoperator
test "$(pwd -P)" = "$1"
test "$(findmnt -no FSTYPE -T .)" = ext4
test "$(git rev-parse --show-toplevel)" = "$1"
test "$(git rev-parse HEAD)" = "$2"
dirty=$(git --no-optional-locks status --porcelain --untracked-files=normal)
test -z "$dirty"
state=.tiny-swarm-world
test -d "$state" && test ! -L "$state"
test "$(stat -c '%u:%a' "$state")" = "$(id -u):700"
contents=$(find "$state" -mindepth 1 -print -quit)
test -z "$contents"
venv=$state/install-venv
python3 -I -m venv "$venv"
"$venv/bin/python" -I -m pip --isolated install --disable-pip-version-check --only-binary=:all: --require-hashes -r requirements.lock -r requirements.build.lock
"$venv/bin/python" -I -m pip --isolated install --disable-pip-version-check --no-deps --no-build-isolation -e .
access=modules/tsw_windows_wsl/access_runtime.py
python3 -I -S -B "$access" --distro TSW-Ubuntu --prepare-binding
python3 -I -S -B "$access" --distro TSW-Ubuntu --prepare-binding --apply
export TSW_HOST_BINDINGS_PATH="$PWD/$state/wsl-host-binding/host-bindings.json"
"$venv/bin/python" -B -c 'import sys; from modules.tsw_windows_wsl import stages, workspace; stages.qualify(sys.argv[1]); workspace.verify_packages()' "$2"
'@
    & "$env:SystemRoot/System32/wsl.exe" -d TSW-Ubuntu -u $config.user --cd $target.Repository --exec /bin/sh -c ($prepare -replace "`r",'') 'tsw-management' $target.Repository $config.management *> $null
    if ($LASTEXITCODE) { exit 3 }
    . "$management/modules/tsw_windows_wsl/checkpoint.ps1"
    . "$management/modules/tsw_windows_wsl/session_registration.ps1"
    . "$management/modules/tsw_windows_wsl/setup_adapters.ps1"
    Start-TswStdioBridge -Plan $target -Revision $config.management
    if (!(Test-TswGuestCheckout $target $config.management)) { exit 3 }
    exit 0
}
$options = @{
    Distro = 'TSW-Ubuntu'; LinuxUser = $config.user; Repository = $config.management_repository
    InstallationRepository = $config.upgrades[$Scenario].installation
    SourceRevision = $config.source; TargetRevision = $config.candidate
    Update = $true; ApproveRelayInspection = $true
    ApplyUpdate = $ApplyUpdate; RecoverUpdate = $RecoverUpdate
}
$evidence = Join-Path (Split-Path -LiteralPath $Plan) "$RunId/act-$Scenario.session"
try {
    Assert-TswAcceptanceSession $management $options $evidence ($SessionCheck -ceq 'bind') $config.fixture.creation
} catch { exit 3 }
if ($SessionCheck) { exit 0 }
& "$management/setup_wsl.ps1" @options
$code = $LASTEXITCODE
if ($code -ne 0) { exit $code }
# A failed post-check cannot turn a possibly committed operation into a retry.
try { Assert-TswAcceptanceSession $management $options $evidence $false $config.fixture.creation } catch { exit 1 }
exit 0
