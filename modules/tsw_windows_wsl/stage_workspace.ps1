#requires -Version 7.3
param(
    [Parameter(Mandatory)][string]$Distro,
    [Parameter(Mandatory)][string]$LinuxUser,
    [Parameter(Mandatory)][string]$Repository,
    [ValidatePattern('^[a-f0-9]{40}\z')][string]$ExpectedRevision
)

$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/setup_plan.ps1"
. "$PSScriptRoot/setup_adapters.ps1"
. "$PSScriptRoot/host_facts.ps1"

$target = New-TswSetupPlan @{
    DryRun = $true
    Distro = $Distro
    LinuxUser = $LinuxUser
    Repository = $Repository
}
if ($target.Code) { throw $target.Message }
$revision = Get-TswWindowsRevision
if ($ExpectedRevision -and $revision -cne $ExpectedRevision) { throw 'Approved checkout changed' }
$minimum = (Get-TswClassicBaseline).FreeDiskBytes
$directory = New-TswBundleDirectory
$bundle = Join-Path $directory.FullName 'HEAD.bundle'
try {
    $digest = Export-TswWorkspaceBundle $bundle $revision
    $wslArgs = Get-TswWorkspaceArguments $target $revision $minimum $bundle $digest
    # Bootstrap from the reviewed Windows source, before trusting any guest files.
    Get-Content -Raw -LiteralPath "$PSScriptRoot/workspace.py" |
        & "$env:SystemRoot/System32/wsl.exe" @wslArgs
    if ($LASTEXITCODE -ne 0) { throw 'Guest workspace staging failed' }
} finally {
    [IO.File]::Delete($bundle)
    $directory.Delete()
}
