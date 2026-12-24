#requires -Version 7.3
# Run once from the reviewed checkout. Only a pending boundary can resume.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Plan,
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{64}$')][string]$Approval,
    [switch]$ContinueOnly,
    [switch]$Remove
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$Plan = (Resolve-Path -LiteralPath $Plan).Path
$name = "TSW-WSL13-$Approval"
if ($Remove) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    return
}
if ((Get-FileHash -LiteralPath $Plan).Hash -ne $Approval) { throw 'Plan changed' }
$report = [IO.Path]::ChangeExtension($Plan, '.report.json')
$root = (Resolve-Path "$PSScriptRoot/../..").Path
Set-Location -LiteralPath $root
if ($ContinueOnly) {
    if (!(Test-Path -LiteralPath $report)) { return }
    $state = Get-Content -Raw -LiteralPath $report | ConvertFrom-Json
    if (!$state.pending -or $state.pending.scenario -notin 'logon','reboot') { return }
} else {
    if (Test-Path -LiteralPath $report) { throw 'Existing run. Use -ContinueOnly.' }
    $owner = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $arguments = '-NoProfile -File "{0}" -Plan "{1}" -Approval {2} -ContinueOnly' -f $PSCommandPath,$Plan,$Approval
    $action = New-ScheduledTaskAction -Execute (Join-Path $PSHOME 'pwsh.exe') -Argument $arguments -WorkingDirectory $root
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $owner
    $principal = New-ScheduledTaskPrincipal -UserId $owner -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Principal $principal | Out-Null
}
& python.exe -B -m modules.tsw_windows_wsl.acceptance --plan $Plan --approve-isolated-lab $Approval
$code = $LASTEXITCODE
if ($code -eq 0) { Unregister-ScheduledTask -TaskName $name -Confirm:$false }
exit $code
