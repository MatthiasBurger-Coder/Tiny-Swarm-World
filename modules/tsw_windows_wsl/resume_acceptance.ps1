#requires -Version 7.3
# Run once from the reviewed checkout. Only a pending boundary can resume.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Plan,
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{64}$')][string]$Approval,
    [switch]$InspectSource,
    [switch]$ContinueOnly,
    [switch]$Remove
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($InspectSource -and ($ContinueOnly -or $Remove)) { exit 2 }
$Plan = (Resolve-Path -LiteralPath $Plan).Path
# A single root task reserves this machine across logout and reboot.
$name = 'TSW-WSL13-HostReservation'
$arguments = '-NoProfile -File "{0}" -Plan "{1}" -Approval {2} -ContinueOnly' -f $PSCommandPath,$Plan,$Approval
$program = Join-Path $PSHOME 'pwsh.exe'
function Assert-Reservation {
    $task = Get-ScheduledTask -TaskPath '\' -TaskName $name -ErrorAction Stop
    if (@($task.Actions).Count -ne 1 -or $task.Actions[0].Arguments -cne $arguments -or
        $task.Actions[0].Execute -ne $program) { throw 'Another plan owns this host' }
}
if ($Remove) {
    Assert-Reservation
    Unregister-ScheduledTask -TaskPath '\' -TaskName $name -Confirm:$false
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
    . "$PSScriptRoot/setup_adapters.ps1"
    . "$PSScriptRoot/acceptance_preflight.ps1"
    $bytes = [IO.File]::ReadAllBytes($Plan)
    if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -ne $Approval) { exit 2 }
    $config = [Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json -AsHashtable
    if (!$InspectSource) {
        $check = 'import json,sys; from modules.tsw_windows_wsl.acceptance_audit import valid_track; sys.exit(not valid_track(json.load(open(sys.argv[1], encoding="utf-8"))))'
        & python.exe -B -c $check $Plan 2>$null
        if ($LASTEXITCODE) { exit 2 }
    }
    try {
        $management = Get-TswAcceptanceManagement $config
        if ($InspectSource -or $config['track'] -cin 'upgrade','recover_upgrade') {
            $mode = if ($InspectSource) { 'draft' } else { 'final' }
            Confirm-TswSourceFixture $Plan $Approval $config $management $mode
            if ($InspectSource) { exit 0 }
        }
    } catch [NotSupportedException] {
        [Console]::Error.WriteLine('WSL12_BLOCKED: executable upgrade unavailable')
        exit 2
    } catch {
        [Console]::Error.WriteLine('WSL12_BLOCKED: acceptance prerequisites unavailable')
        exit 2
    }
    if ((Get-FileHash -LiteralPath $Plan).Hash -ne $Approval) { throw 'Plan changed' }
    $owner = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $action = New-ScheduledTaskAction -Execute $program -Argument $arguments -WorkingDirectory $root
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $owner
    $principal = New-ScheduledTaskPrincipal -UserId $owner -LogonType Interactive -RunLevel Limited
    if (Get-ScheduledTask -TaskPath '\' | Where-Object TaskName -eq $name) {
        throw 'Windows host already reserved for acceptance'
    }
    Register-ScheduledTask -TaskPath '\' -TaskName $name -Action $action -Trigger $trigger -Principal $principal | Out-Null
}
Assert-Reservation
& python.exe -B -m modules.tsw_windows_wsl.acceptance --plan $Plan --approve-isolated-lab $Approval
$code = $LASTEXITCODE
if ($code -eq 0) {
    Assert-Reservation
    Unregister-ScheduledTask -TaskPath '\' -TaskName $name -Confirm:$false
}
exit $code
