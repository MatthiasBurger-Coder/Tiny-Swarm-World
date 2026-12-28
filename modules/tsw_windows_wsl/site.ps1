#requires -Version 7.3
# Bind the reviewed #577 scenario suite to one approved isolated profile.
param([string]$Step, [string]$RunId, [string]$Plan)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$config = Get-Content -Raw -LiteralPath $Plan | ConvertFrom-Json -AsHashtable
if ($RunId -cnotmatch '^[a-f0-9]{32}$') { throw 'Unexpected run id' }
$dir = Join-Path $PSScriptRoot $RunId
function Invoke-Scenario([string]$Name) {
    $outcome = Join-Path $dir "$Name.json"
    if (Test-Path -LiteralPath $outcome) { throw 'Repeated step' }
    # Keep interactive prompts on the console. Only read the structured result.
    $arguments = @('-B', '-m', 'modules.tsw_windows_wsl.scenario_suite', '--step', $Name,
        '--run', $RunId, '--plan', $Plan, '--result', $outcome)
    $isolated = $config.ContainsKey('portainer_auth') -or
        ($config.ContainsKey('candidate_directory') -and $config['track'] -cin 'upgrade','recover_upgrade')
    if ($isolated) {
        . ./modules/tsw_windows_wsl/setup_adapters.ps1
        . ./modules/tsw_windows_wsl/acceptance_preflight.ps1
        Push-Location -LiteralPath (Get-TswAcceptanceManagement $config)
    }
    try {
        if ($Name.StartsWith('act-', [StringComparison]::Ordinal)) {
            & python.exe @arguments | Out-Host
        } else {
            & python.exe @arguments | Out-Null
        }
        $code = $LASTEXITCODE
    } finally {
        if ($isolated) { Pop-Location }
    }
    if ($code -eq 2) { throw 'WSL12_BLOCKED' }
    if ($code -ne 0) { throw 'Scenario unavailable' }
    $item = Get-Item -LiteralPath $outcome
    if ($item.Length -gt 16384 -or $item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Invalid result'
    }
    $record = Get-Content -LiteralPath $outcome -Raw | ConvertFrom-Json -AsHashtable
    if ($record.run -cne $RunId -or $record.step -cne $Name -or
        $record.candidate -cne $config.candidate -or $record.profile -cne $config.profile -or
        $record.management -cne $config.management -or $record.kind -cne 'windows-live') { throw 'Unrelated result' }
    return [hashtable]$record.facts
}

function Invoke-Conflict {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,443)
    $listener.ExclusiveAddressUse = $true
    try {
        # On Windows the Server getter can reapply socket options after binding.
        $socket = $listener.Server
        $listener.Start()
        $details = & pwsh.exe -NoProfile -File ./setup_wsl.ps1 -Preflight | ConvertFrom-Json
        $warning = @($details.Checks | Where-Object { $_.Check -eq 'Ingress' -and $_.Status -eq 'warning' })
        if ($warning.Count -ne 1) { throw 'Conflict not detected' }
        $reply = Invoke-Scenario 'act-conflict'
        if ($reply.refused -isnot [bool] -or !$reply.refused -or !$socket.IsBound) {
            throw 'Safe refusal unverified'
        }
    } finally { $listener.Stop() }
    return @{ok=$true}
}

switch ($Step) {
    'baseline' {
        New-Item -ItemType Directory -Path $dir -ErrorAction Stop | Out-Null
        if ($config.track -in 'upgrade','recover_upgrade') { return Invoke-Scenario $Step }
        & pwsh.exe -NoProfile -File ./setup_wsl.ps1 -Preflight *> $null
        if ($LASTEXITCODE) { throw 'Host unavailable' }
        & pwsh.exe -NoProfile -File ./setup_wsl.ps1 -PlanResources *> $null
        if ($LASTEXITCODE) { throw 'Resources unavailable' }
        return Invoke-Scenario $Step
    }
    'act-conflict' { return Invoke-Conflict }
    'observe-conflict' {
        $facts = Invoke-Scenario $Step
        $busy = @([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() | ForEach-Object Port)
        $facts.restored = $facts.restored -and 443 -notin $busy
        return $facts
    }
    default { return Invoke-Scenario $Step }
}
