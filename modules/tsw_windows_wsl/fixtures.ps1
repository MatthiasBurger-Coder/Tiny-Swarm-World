#requires -Version 7.3
param([string]$Step, [string]$RunId, [string]$Plan)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$config = Get-Content -Raw -LiteralPath $Plan | ConvertFrom-Json -AsHashtable
$target = @{ Distro = 'TSW-Ubuntu'; LinuxUser = $config.user; Repository = $config.repository }
$baseline = Join-Path $PSScriptRoot "$RunId-baseline.json"

function Get-LabInventory {
    $items = @(wsl.exe --list --quiet | ForEach-Object { $_.Replace([string][char]0,'').Trim() } |
        Where-Object { $_ -and $_ -ne 'TSW-Ubuntu' } | Sort-Object)
    if ($LASTEXITCODE) { throw 'WSL inventory unavailable' }
    $settings = Join-Path $HOME '.wslconfig'
    $hash = if (Test-Path -LiteralPath $settings) { (Get-FileHash -LiteralPath $settings).Hash } else { 'absent' }
    return @{ other = ($items -join '|'); settings = $hash }
}

function Invoke-ProfileStep {
    $path = Join-Path $PSScriptRoot 'site.ps1'
    if ((Get-FileHash -LiteralPath $path).Hash -ne $config.site_sha256) { throw 'Unapproved site adapter' }
    $reply = & $path -Step $Step -RunId $RunId -Plan $Plan
    if ($reply -isnot [hashtable]) { throw 'Missing observation' }
    return $reply
}

switch ($Step) {
    'baseline' {
        $baselineCheck = Invoke-ProfileStep
        if ($baselineCheck.ready -isnot [bool] -or !$baselineCheck.ready) { throw 'Site unavailable' }
        Get-LabInventory | ConvertTo-Json | Set-Content -LiteralPath $baseline
        return @{ready=$true}
    }
    'observe-preview' {
        $prior = Get-Content -LiteralPath $baseline -Raw | ConvertFrom-Json
        $after = Get-LabInventory
        return @{readonly=($after.settings -eq $prior.settings -and $after.other -eq $prior.other); intervention=$false}
    }
    'stage-and-bind' {
        & ./modules/tsw_windows_wsl/stage_workspace.ps1 @target *> $null
        if ($LASTEXITCODE) { throw 'Stage failed' }
        $access = @('-d','TSW-Ubuntu','-u',$config.user,'--cd',$config.repository,'--exec',
            '/usr/bin/python3','-I','-S','-B','modules/tsw_windows_wsl/access_runtime.py',
            '--distro','TSW-Ubuntu','--prepare-binding')
        wsl.exe @access *> $null
        if ($LASTEXITCODE) { throw 'Binding preview failed' }
        wsl.exe @access --apply *> $null
        return @{ok=($LASTEXITCODE -eq 0)}
    }
    'observe-provision' {
        $sha = wsl.exe -d TSW-Ubuntu -u $config.user --cd $config.repository --exec git rev-parse HEAD
        if ($LASTEXITCODE) { throw 'Guest checkout inaccessible' }
        $info = (wsl.exe -l -v | Out-String).Replace([string][char]0,'')
        wsl.exe -d TSW-Ubuntu -u $config.user --cd $config.repository --exec test -d .tiny-swarm-world/wsl-host-binding
        return @{wsl2=($info -match '(?m)TSW-Ubuntu\s+.+\s+2\s*$'); binding=($LASTEXITCODE -eq 0)
                 revision=($sha -ceq $config.candidate); intervention=$false}
    }
    'observe-prepare' {
        & ./setup_wsl.ps1 @target -PreviewLinux *> $null
        return @{prepared=($LASTEXITCODE -eq 0); intervention=$false}
    }
    'observe-cleanup' {
        $reply = Invoke-ProfileStep
        $prior = Get-Content -LiteralPath $baseline -Raw | ConvertFrom-Json
        $after = Get-LabInventory
        $reply.unrelated = $reply.unrelated -and $after.other -eq $prior.other
        $reply.settings = $reply.settings -and $after.settings -eq $prior.settings
        return $reply
    }
    default { return Invoke-ProfileStep }
}
