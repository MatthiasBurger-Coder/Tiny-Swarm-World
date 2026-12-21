#requires -Version 7.3
[CmdletBinding(PositionalBinding=$false)]
param(
    [string]$Distro,
    [string]$LinuxUser,
    [string]$Repository,
    [switch]$DryRun,
    [switch]$Diagnose,
    [switch]$Resume,
    [switch]$Update,
    [switch]$Repair
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$moduleRoot = Join-Path $PSScriptRoot 'modules/tsw_windows_wsl'
. "$moduleRoot/setup_plan.ps1"
$plan = New-TswSetupPlan @{
    Distro = $Distro; LinuxUser = $LinuxUser; Repository = $Repository
    DryRun = $DryRun; Diagnose = $Diagnose; Resume = $Resume; Update = $Update; Repair = $Repair
}
if ($plan.Code -ne 0) {
    Write-Output $plan.Message
    exit $plan.Code
}
. "$moduleRoot/setup_adapters.ps1"
$result = Invoke-TswSetupPlan $plan (New-TswSetupAdapters)
Write-Output $result.Message
exit $result.Code
