# Keep a single prepared WSL guest active during the Windows owner's session.
[CmdletBinding(DefaultParameterSetName='Inspect')]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$')][string]$Distro,
    [Parameter(ParameterSetName='Inspect')][switch]$UpdateSnapshot,
    [Parameter(ParameterSetName='Inspect')][hashtable]$SuccessorPlan,
    [Parameter(ParameterSetName='Apply')][switch]$Apply,
    [Parameter(ParameterSetName='Apply')][switch]$StartNodes,
    [Parameter(ParameterSetName='Apply')][switch]$ApproveRootObservations,
    [Parameter(ParameterSetName='Apply')][switch]$ApproveServiceRecovery,
    [Parameter(ParameterSetName='Apply')][ValidatePattern('^[A-F0-9]{64}\z')][string]$LinkDigest,
    [Parameter(ParameterSetName='Remove')][switch]$Remove,
    [Parameter(ParameterSetName='Foreground')][switch]$Foreground
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Run as the Windows distribution owner' }
$owner = [Security.Principal.WindowsIdentity]::GetCurrent()
$taskName = "TinySwarmWorld-Session-$Distro"
$description = "Tiny Swarm World WSL session v1 $($owner.User.Value) $Distro"
$wsl = Join-Path $env:SystemRoot 'System32\wsl.exe'
$arguments = "--distribution $Distro --user nobody --cd / --exec /usr/bin/sleep infinity"

. "$PSScriptRoot/session_registration.ps1"
if ($null -ne $SuccessorPlan) {
    if (!$UpdateSnapshot) { throw 'Successor inspection requires a snapshot' }
    . "$PSScriptRoot/checkpoint.ps1"
    . "$PSScriptRoot/setup_plan.ps1"
    . "$PSScriptRoot/successor_session.ps1"
}
Assert-TswSessionConsent $Apply $StartNodes $ApproveRootObservations
if ($LinkDigest -and !$StartNodes) { throw 'A session link requires explicit node startup approval' }
if ($ApproveServiceRecovery -and !$LinkDigest) { throw 'Service recovery requires a reviewed session link' }
$pwsh = Join-Path $PSHOME 'pwsh.exe'
function Get-TswNodeArguments($Digest, [bool]$Linked, [bool]$Recover) {
    $suffix = if ($Linked) { ' -Linked' } else { '' }
    if ($Recover) { $suffix += ' -ApproveServiceRecovery' }
    return "-NoProfile -NonInteractive -File `"$PSScriptRoot/session_start.ps1`" -Distro $Distro -Digest $Digest -ApproveRootObservations$suffix"
}

function Test-TswSessionOwner([string]$Account) {
    # Task Scheduler can return the local account without its machine prefix.
    if ($Account -eq $owner.User.Value) { return $true }
    try {
        $sid = ([Security.Principal.NTAccount]::new($Account)).Translate([Security.Principal.SecurityIdentifier])
        return $sid.Value -eq $owner.User.Value
    } catch { return $false }
}

function Get-TswSessionTask {
    if ($UpdateSnapshot) {
        $tasks = @(Get-TswUpdateTask $taskName)
    } else {
        $tasks = @(Get-ScheduledTask -TaskPath '\' | Where-Object TaskName -eq $taskName)
    }
    if ($tasks.Count -eq 0) { return }
    $task = $tasks[0]
    $expectedExecutable = $wsl
    $expectedArguments = $arguments
    if ($task.Description -cne $description) {
        if ($task.Description -cnotmatch ('^' + [regex]::Escape($description) + ' (observed|linked|recovery)-nodes ([A-F0-9]{64})\z')) {
            throw 'Unexpected session task'
        }
        $expectedExecutable = $pwsh
        $expectedArguments = Get-TswNodeArguments $Matches[2] ($Matches[1] -cne 'observed') ($Matches[1] -ceq 'recovery')
    }
    if ($tasks.Count -ne 1 -or
        -not (Test-TswSessionOwner $task.Principal.UserId) -or
        $task.Principal.LogonType -ne 'Interactive' -or $task.Principal.RunLevel -ne 'Limited' -or
        @($task.Actions).Count -ne 1 -or $task.Actions[0].Execute -ne $expectedExecutable -or
        ($null -eq $SuccessorPlan -and $task.Actions[0].Arguments -cne $expectedArguments) -or
        @($task.Triggers).Count -ne 1 -or
        $task.Triggers[0].CimClass.CimClassName -ne 'MSFT_TaskLogonTrigger' -or
        -not (Test-TswSessionOwner $task.Triggers[0].UserId) -or
        $task.Settings.ExecutionTimeLimit -ne 'PT0S' -or
        $task.Settings.MultipleInstances -ne 'IgnoreNew') {
        throw 'Session task ownership or configuration differs. Inspect it manually.'
    }
    return $task
}

$existing = Get-TswSessionTask
if ($Remove) {
    if ($existing) {
        if ($existing.State -eq 'Running') { Stop-ScheduledTask -InputObject $existing }
        Unregister-ScheduledTask -InputObject $existing -Confirm:$false
        if (Get-TswSessionTask) { throw 'Session task removal failed' }
    }
    Write-Output 'Session task absent'
    return
}

$config = Join-Path $env:ProgramData 'TinySwarmWorld\WslBridge\bundle\tws-wsl-bridge.config.json'
$bridge = Get-Content -Raw -LiteralPath $config | ConvertFrom-Json
if ($bridge.distro -cne $Distro -or $bridge.listenAddress -ne '127.0.0.1' -or
    $bridge.hostsAddress -ne '127.0.0.1') { throw 'Bridge target or loopback binding differs' }
$entries = @(Get-ChildItem 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss' |
    ForEach-Object { Get-ItemProperty -LiteralPath $_.PSPath })
if ($UpdateSnapshot) {
    if ($null -ne $SuccessorPlan) {
        $link = Get-TswSuccessorLink $SuccessorPlan $existing $entries $Distro
        return @{
            Snapshot = Get-TswUpdateSnapshot $entries $Distro $existing
            Correlation = $link.Correlation
            Services = $link.Services
        }
    }
    return Get-TswUpdateSnapshot $entries $Distro $existing
}
Assert-TswSessionRegistration -Entries $entries -Distro $Distro
if ($Foreground) {
    if ($existing) { throw 'A managed session task already exists' }
    & $wsl --distribution $Distro --user nobody --cd / --exec /usr/bin/sleep infinity
    if ($LASTEXITCODE -ne 0) { throw 'WSL session ended unexpectedly' }
    return
}
if (-not $Apply) {
    if ($existing) {
        Write-Output "Session task status: $($existing.State)"
        if ($existing.Description -cmatch ' (observed|linked|recovery)-nodes ([A-F0-9]{64})\z') {
            $policy = $Matches[1]
            $digest = $Matches[2]
            $resultPath = Join-Path $env:LOCALAPPDATA "TinySwarmWorld/WSL/$Distro.session-result"
            Write-Output (Get-TswSessionResult $resultPath $digest)
            if ($policy -ceq 'recovery') { Write-Output (Get-TswSessionResult "$resultPath.services" $digest -Services) }
        }
    }
    else { Write-Output "Plan: keep $Distro active at owner logon" }
    return
}
$executable = $wsl
$taskDescription = $description
if ($StartNodes) {
    if ($PSVersionTable.PSVersion -lt [version]'7.3') { throw 'Use PowerShell 7.3 or later' }
    . "$PSScriptRoot/checkpoint.ps1"
    . "$PSScriptRoot/setup_plan.ps1"
    . "$PSScriptRoot/setup_adapters.ps1"
    $root = Join-Path $env:LOCALAPPDATA 'TinySwarmWorld/WSL'
    if ($LinkDigest) {
        $checkpoint = Join-Path $root "$Distro.session-$LinkDigest.json"
        $digest = $LinkDigest
        $taskDescription = "$description linked-nodes $digest"
    } else {
        $checkpoint = Join-Path $root "$Distro.install.json"
        $digest = (Get-FileHash -LiteralPath $checkpoint -Algorithm SHA256).Hash
        $taskDescription = "$description observed-nodes $digest"
    }
    $target = Get-TswSessionTarget $checkpoint $Distro $digest -Linked:([bool]$LinkDigest)
    if ((Get-TswWindowsRevision) -cne $target.Revision -or (Get-TswRegistrationId $Distro) -cne $target.Registration) {
        throw 'Session identity changed'
    }
    $executable = $pwsh
    if ($ApproveServiceRecovery) {
        if (!$target.ContainsKey('Services')) { throw 'Review a link with -IncludeServices first' }
        $taskDescription = "$description recovery-nodes $digest"
    }
    $arguments = Get-TswNodeArguments $digest ([bool]$LinkDigest) ([bool]$ApproveServiceRecovery)
}
if ($existing -and $existing.Description -cne $taskDescription) {
    throw 'Review and remove the current session task before changing startup policy.'
}
if (-not $existing) {
    $action = New-ScheduledTaskAction -Execute $executable -Argument $arguments
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $owner.Name
    $principal = New-ScheduledTaskPrincipal -UserId $owner.Name -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
    $null = Register-ScheduledTask -TaskName $taskName -TaskPath '\' -Action $action -Trigger $trigger `
        -Principal $principal -Settings $settings -Description $taskDescription
    $existing = Get-TswSessionTask
    if (-not $existing) { throw 'Cannot verify registered session task' }
}
if ($existing.State -ne 'Running') { Start-ScheduledTask -InputObject $existing }
Start-Sleep -Seconds 4
if ((Get-TswSessionTask).State -ne 'Running') { throw 'Session failed. Check interactive logon and task history.' }
Write-Output "Session task running for $Distro. Inspect the session again for the last node check. Verify services separately."
