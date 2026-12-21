# Keep a single prepared WSL guest active during the Windows owner's session.
[CmdletBinding(DefaultParameterSetName='Inspect')]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$')][string]$Distro,
    [Parameter(ParameterSetName='Apply')][switch]$Apply,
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

function Test-TswSessionOwner([string]$Account) {
    # Task Scheduler can return the local account without its machine prefix.
    if ($Account -eq $owner.User.Value) { return $true }
    try {
        $sid = ([Security.Principal.NTAccount]::new($Account)).Translate([Security.Principal.SecurityIdentifier])
        return $sid.Value -eq $owner.User.Value
    } catch { return $false }
}

function Get-TswSessionTask {
    $tasks = @(Get-ScheduledTask -TaskPath '\' | Where-Object TaskName -eq $taskName)
    if ($tasks.Count -eq 0) { return }
    $task = $tasks[0]
    if ($tasks.Count -ne 1 -or $task.Description -cne $description -or
        -not (Test-TswSessionOwner $task.Principal.UserId) -or
        $task.Principal.LogonType -ne 'Interactive' -or $task.Principal.RunLevel -ne 'Limited' -or
        @($task.Actions).Count -ne 1 -or $task.Actions[0].Execute -ne $wsl -or
        $task.Actions[0].Arguments -cne $arguments -or @($task.Triggers).Count -ne 1 -or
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
$guests = @(Get-ChildItem 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss' |
    ForEach-Object { Get-ItemProperty -LiteralPath $_.PSPath } |
    Where-Object { $_.DistributionName -ceq $Distro -and $_.Version -eq 2 })
if ($guests.Count -ne 1) { throw 'Expected one registered WSL2 distribution for this owner' }
if ($Foreground) {
    if ($existing) { throw 'A managed session task already exists' }
    & $wsl --distribution $Distro --user nobody --cd / --exec /usr/bin/sleep infinity
    if ($LASTEXITCODE -ne 0) { throw 'WSL session ended unexpectedly' }
    return
}
if (-not $Apply) {
    if ($existing) { Write-Output "Session task status: $($existing.State)" }
    else { Write-Output "Plan: keep $Distro active at owner logon" }
    return
}
if (-not $existing) {
    $action = New-ScheduledTaskAction -Execute $wsl -Argument $arguments
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $owner.Name
    $principal = New-ScheduledTaskPrincipal -UserId $owner.Name -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
    $null = Register-ScheduledTask -TaskName $taskName -TaskPath '\' -Action $action -Trigger $trigger `
        -Principal $principal -Settings $settings -Description $description
    $existing = Get-TswSessionTask
    if (-not $existing) { throw 'Cannot verify registered session task' }
}
if ($existing.State -ne 'Running') { Start-ScheduledTask -InputObject $existing }
Start-Sleep -Seconds 4
if ((Get-TswSessionTask).State -ne 'Running') { throw 'Session failed. Check interactive logon and task history.' }
Write-Output "Session task running for $Distro. Verify service readiness separately."
