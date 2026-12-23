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

$target = New-TswSetupPlan @{
    Diagnose = $true; Distro = $Distro; LinuxUser = $LinuxUser; Repository = $Repository
}
$source = New-TswSetupPlan @{
    Diagnose = $true; Distro = $Distro; LinuxUser = $LinuxUser; Repository = $InstallationRepository
}
if ($target.Code -or $source.Code -or $Repository -ceq $InstallationRepository) {
    throw 'Specify distinct session and installation checkouts under the operator home.'
}
$target.InstallationRepository = $InstallationRepository
$root = Join-Path $env:LOCALAPPDATA 'TinySwarmWorld/WSL'
$lock = Open-TswSetupLock $root
try {
    $registration = Get-TswRegistrationId $Distro
    $revision = Get-TswWindowsRevision
    $result = Invoke-TswSetupPlan $target (New-TswSetupAdapters)
    if ($result.Code) { throw $result.Message }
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
