#requires -Version 7.3
param(
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\z')][string]$Distro,
    [Parameter(Mandatory)][ValidatePattern('^[A-F0-9]{64}\z')][string]$Digest,
    [switch]$Linked,
    [switch]$ApproveRootObservations
)
if (!$ApproveRootObservations) { throw 'Explicit owner observation approval required' }
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/checkpoint.ps1"
. "$PSScriptRoot/session_registration.ps1"
. "$PSScriptRoot/setup_plan.ps1"
. "$PSScriptRoot/setup_adapters.ps1"
$root = Join-Path $env:LOCALAPPDATA 'TinySwarmWorld/WSL'
$lock = Open-TswSetupLock $root
try {
    $resultPath = Join-Path $root "$Distro.session-result"
    Set-TswSessionResult $resultPath $Digest 'preflight-unverified'
    $name = if ($Linked) { "$Distro.session-$Digest.json" } else { "$Distro.install.json" }
    $target = Get-TswSessionTarget (Join-Path $root $name) $Distro $Digest -Linked:$Linked
    $revision = Get-TswWindowsRevision
    if ($revision -cne $target.Revision -or (Get-TswRegistrationId $Distro) -cne $target.Registration) {
        throw 'Session identity changed'
    }
    # The first check wakes the selected guest. Allow the bridge heartbeat to settle.
    $ready = $false
    foreach ($attempt in 1..6) {
        try {
            $proof = 'C:\ProgramData\TinySwarmWorld\SessionInventory\result.json'
            if (Test-Path -LiteralPath $proof) {
                Assert-TswInventoryProtection
                $session = [Diagnostics.Process]::GetCurrentProcess().SessionId
                $login = Get-CimInstance Win32_Process -Filter "Name='winlogon.exe' AND SessionId=$session"
                $epoch = $login.CreationDate.ToUniversalTime().Ticks
                $argsList = Get-TswGuestArguments $target $revision SessionInventory "$session-$epoch"
                $ready = (Invoke-TswGuestProcess -Arguments $argsList) -ceq 'inventory-verified'
            } else {
                $ready = Test-TswGuestCheckout $target $revision
            }
        } catch { $ready = $false }
        if ($ready) { break }
        Start-Sleep -Seconds 5
    }
    if (!$ready -or (Get-TswRegistrationId $Distro) -cne $target.Registration) { throw 'Session unavailable' }
    $target.Mode = if ($Linked) { 'LinkedSessionNodes' } else { 'SessionNodes' }
    $target.ApproveRootObservations = [bool]$ApproveRootObservations
    Set-TswSessionResult $resultPath $Digest 'nodes-unverified'
    $verified = $false
    try {
        if ((Invoke-TswLinuxStage $target $revision) -ne 0) { throw 'Node startup unverified' }
        $verified = $true
    } catch {
        Write-Warning 'Node startup unverified. Keeping the verified guest active for inspection.'
    }
    if ((Get-TswRegistrationId $Distro) -cne $target.Registration) { throw 'Registration changed' }
    if ($verified) { Set-TswSessionResult $resultPath $Digest 'nodes-verified' }
} finally { $lock.Dispose() }
& "$env:SystemRoot/System32/wsl.exe" --distribution $Distro --user nobody --cd / --exec /usr/bin/sleep infinity
exit $LASTEXITCODE
