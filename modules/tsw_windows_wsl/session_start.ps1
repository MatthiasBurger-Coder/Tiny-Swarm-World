#requires -Version 7.3
param(
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\z')][string]$Distro,
    [Parameter(Mandatory)][ValidatePattern('^[A-F0-9]{64}\z')][string]$Digest,
    [switch]$Linked,
    [switch]$ApproveServiceRecovery,
    [switch]$ApproveRootObservations
)
if (!$ApproveRootObservations) { throw 'Explicit owner observation approval required' }
if ($ApproveServiceRecovery -and !$Linked) { throw 'Service recovery requires a link' }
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
    if ($ApproveServiceRecovery) { Set-TswSessionResult "$resultPath.services" $Digest 'services-unverified' }
    $name = if ($Linked) { "$Distro.session-$Digest.json" } else { "$Distro.install.json" }
    $target = Get-TswSessionTarget (Join-Path $root $name) $Distro $Digest -Linked:$Linked
    $revision = Get-TswWindowsRevision
    if ($revision -cne $target.Revision -or (Get-TswRegistrationId $Distro) -cne $target.Registration) {
        throw 'Session identity changed'
    }
    Start-TswStdioBridge -Plan $target -Revision $revision
    $ready = $false
    $inventoryLogon = $null
    $attempts = if ($ApproveServiceRecovery) { 24 } else { 6 }
    foreach ($attempt in 1..$attempts) {
        try {
            $session = [Diagnostics.Process]::GetCurrentProcess().SessionId
            $login = Get-CimInstance Win32_Process -Filter "Name='winlogon.exe' AND SessionId=$session"
            $epoch = $login.CreationDate.ToUniversalTime().Ticks
            $argsList = Get-TswGuestArguments $target $revision SessionInventory "$session-$epoch"
            $ready = (Invoke-TswGuestProcess -Arguments $argsList) -ceq 'inventory-verified' -and
                (Test-TswStdioBridge -Distro $Distro -Revision $revision -Registration $target.Registration)
            if ($ready) { $inventoryLogon = "$session-$epoch" }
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
    else { Set-TswSessionResult $resultPath $Digest 'nodes-failed' }
    if ($verified -and $ApproveServiceRecovery) {
        $servicesVerified = $false
        $phase = 'identity'
        try {
            $session = [Diagnostics.Process]::GetCurrentProcess().SessionId
            $login = Get-CimInstance Win32_Process -Filter "Name='winlogon.exe' AND SessionId=$session"
            $target.Logon = "$session-$($login.CreationDate.ToUniversalTime().Ticks)"
            if ($inventoryLogon -cne $target.Logon) { throw 'Unverified owner session' }
            $target.ApproveServiceRecovery = $true
            $target.Mode = 'RecoverServices'
            if ((Get-TswWindowsRevision) -cne $revision) { throw 'Revision changed' }
            $phase = 'recovery'
            $code = Invoke-TswLinuxStage $target $revision
            if ($code -in 41,42,43,44) { $phase = @('initial','second','before-claim','final')[$code - 41] }
            if ($code -ne 0) { throw 'Guest services unverified' }
            $deadline = [DateTime]::UtcNow.AddMinutes(5)
            $target.Mode = 'VerifyServices'
            do {
                $phase = 'routes'
                try { $routes = Test-TswServiceRoutes } catch { $routes = $false }
                if ($routes) { $phase = 'verification' }
                if ($routes -and (Invoke-TswLinuxStage $target $revision) -eq 0 -and [DateTime]::UtcNow -le $deadline) {
                    if ((Get-TswRegistrationId $Distro) -cne $target.Registration) { throw 'Registration changed' }
                    Set-TswSessionResult "$resultPath.services" $Digest 'services-verified'
                    $servicesVerified = $true
                    break
                }
                Start-Sleep -Seconds 10
            } while ([DateTime]::UtcNow -lt $deadline)
        } catch { Write-Warning 'Services unverified. Keeping the guest active for inspection.' }
        if (!$servicesVerified -and (Get-TswRegistrationId $Distro) -ceq $target.Registration) {
            Set-TswSessionResult "$resultPath.services" $Digest 'services-failed' -Phase $phase
        }
    }
} finally { $lock.Dispose() }
& "$env:SystemRoot/System32/wsl.exe" --distribution $Distro --user nobody --cd / --exec /usr/bin/sleep infinity
exit $LASTEXITCODE
