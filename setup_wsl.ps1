#requires -Version 7.3
<#
.SYNOPSIS
Review and continue the experimental Classic setup for TSW-Ubuntu.
.DESCRIPTION
Run without arguments from a clean Windows checkout. Approve only the
displayed revision and changes. After a restart or interruption, wait for
any active setup to finish. Rerun from the same checkout and Windows account.
If access is unverified, use the displayed -Diagnose command.
Use -Preflight for read-only host checks or one explicit advanced mode.
#>
[CmdletBinding(PositionalBinding=$false)]
param(
    [string]$Distro,
    [string]$LinuxUser,
    [string]$Repository,
    [switch]$DryRun,
    [switch]$PreviewLinux,
    [switch]$PrepareLinux,
    [switch]$Install,
    [switch]$Preflight,
    [switch]$PlanResources,
    [switch]$ApproveGlobalConfig,
    [switch]$EnableFeatures,
    [switch]$ApproveFeatures,
    [switch]$Provision,
    [switch]$ApproveProvision,
    [string]$UbuntuImage,
    [string]$UbuntuSha256,
    [switch]$Diagnose,
    [switch]$SanitizedReport,
    [switch]$Resume,
    [switch]$Update,
    [string]$SourceRevision,
    [string]$TargetRevision,
    [string]$InstallationRepository,
    [string]$AdoptionManifest,
    [string]$InfrastructureRoot,
    [switch]$RecoverUpdate,
    [switch]$ApplyUpdate,
    [switch]$ApproveRelayInspection,
    [switch]$Repair
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$moduleRoot = Join-Path $PSScriptRoot 'modules/tsw_windows_wsl'
. "$moduleRoot/checkpoint.ps1"
. "$moduleRoot/session_registration.ps1"
. "$moduleRoot/setup_plan.ps1"
. "$moduleRoot/guided.ps1"
. "$moduleRoot/host_preflight.ps1"
. "$moduleRoot/resource_plan.ps1"
. "$moduleRoot/resource_config.ps1"
. "$moduleRoot/provision.ps1"
$plan = New-TswSetupPlan @{
    HasArguments = $PSBoundParameters.Count -gt 0
    Distro = $Distro; LinuxUser = $LinuxUser; Repository = $Repository
    Preflight = $Preflight; SanitizedReport = $SanitizedReport
    SourceRevision = $SourceRevision; TargetRevision = $TargetRevision
    InstallationRepository = $InstallationRepository; AdoptionManifest = $AdoptionManifest
    InfrastructureRoot = $InfrastructureRoot
    RecoverUpdate = $RecoverUpdate; ApplyUpdate = $ApplyUpdate; ApproveRelayInspection = [bool]$ApproveRelayInspection
    PreviewLinux = $PreviewLinux; PrepareLinux = $PrepareLinux; Install = $Install
    EnableFeatures = $EnableFeatures; ApproveFeatures = $ApproveFeatures
    Provision = $Provision; ApproveProvision = $ApproveProvision
    UbuntuImage = $UbuntuImage; UbuntuSha256 = $UbuntuSha256
    PlanResources = $PlanResources; ApproveGlobalConfig = $ApproveGlobalConfig
    DryRun = $DryRun; Diagnose = $Diagnose; Resume = $Resume; Update = $Update; Repair = $Repair
}
if ($plan.Code -ne 0) {
    Write-Output $plan.Message
    exit $plan.Code
}
. "$moduleRoot/setup_adapters.ps1"
. "$moduleRoot/host_facts.ps1"
. "$moduleRoot/provision_adapters.ps1"
$result = Invoke-TswSetupPlan $plan (New-TswSetupAdapters)
if ($result.ContainsKey('Report')) {
    $result.Report | ConvertTo-Json -Depth 6
} else {
    Write-Output $result.Message
}
exit $result.Code
