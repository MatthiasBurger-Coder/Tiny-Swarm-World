#requires -Version 7.3
[CmdletBinding(PositionalBinding=$false)]
param(
    [Parameter(Mandatory)][string]$Distro,
    [Parameter(Mandatory)][string]$LinuxUser,
    [Parameter(Mandatory)][string]$Repository,
    [Parameter(Mandatory)][string]$InstallationRepository,
    [switch]$IncludeServices,
    [ValidatePattern('^[A-F0-9]{64}\z')][string]$ApproveDigest
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/setup_plan.ps1"
. "$PSScriptRoot/setup_adapters.ps1"
. "$PSScriptRoot/session_registration.ps1"
. "$PSScriptRoot/checkpoint.ps1"
. "$PSScriptRoot/host_preflight.ps1"
. "$PSScriptRoot/host_facts.ps1"
. "$PSScriptRoot/provision.ps1"
. "$PSScriptRoot/provision_adapters.ps1"

$target = New-TswSetupPlan @{
    Diagnose = $true; Distro = $Distro; LinuxUser = $LinuxUser; Repository = $Repository
}
$source = New-TswSetupPlan @{
    Diagnose = $true; Distro = $Distro; LinuxUser = $LinuxUser; Repository = $InstallationRepository
}
if ($target.Code -or $source.Code -or ($Repository -ceq $InstallationRepository -and !$IncludeServices)) {
    throw 'Same-checkout enrollment requires a valid installation and explicit service approval.'
}
$target.InstallationRepository = $InstallationRepository
$root = Join-Path $env:LOCALAPPDATA 'TinySwarmWorld/WSL'
$lock = Open-TswSetupLock $root
try {
    $registration = Get-TswRegistrationId $Distro
    $revision = Get-TswWindowsRevision
    $adapters = New-TswSetupAdapters
    if ($Repository -ceq $InstallationRepository) {
        # The owner imports the new issuer after session registration. HTTPS is
        # verified by the running session and again by the independent observer.
        $hostReport = Get-TswHostReport (& $adapters.Facts) (& $adapters.Baseline)
        if ($hostReport.Status -eq 'blocker' -or !(& $adapters.Running $target) -or
            !(& $adapters.Verify $target $revision)) { throw 'Platform preflight failed' }
        foreach ($stage in 'prepare','install') {
            if ((Get-TswCheckpointStatus $target $adapters $revision $registration $stage) -cne 'returned') {
                throw 'Expected returned platform checkpoints'
            }
        }
    } else {
        $result = Invoke-TswSetupPlan $target $adapters
        if ($result.Code) { throw $result.Message }
    }
    $action = if ($IncludeServices) { 'LinkServices' } else { 'LinkSession' }
    $arguments = Get-TswGuestArguments $target $revision $action '-'
    $proof = Invoke-TswGuestProcess -Arguments $arguments
    $link = New-TswSessionLink $target $revision $registration (Get-TswSessionOwnerSid) $proof
    if ($link.Contains('Services') -ne [bool]$IncludeServices) { throw 'Unexpected service preview' }
    if ((Get-TswRegistrationId $Distro) -cne $registration -or (Get-TswWindowsRevision) -cne $revision) {
        throw 'Guest or controller changed during enrollment.'
    }
    Save-TswSessionLink $root $link $ApproveDigest | ConvertTo-Json
} finally { $lock.Dispose() }
