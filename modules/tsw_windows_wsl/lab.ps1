#requires -Version 7.3
# Copy to a protected external lab directory. Hooks own disposable fixtures only.
param(
    [ValidateSet('Baseline','Act','Observe')][string]$Phase,
    [string]$Scenario,
    [string]$RunId,
    [string]$Plan
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$config = Get-Content -LiteralPath $Plan -Raw | ConvertFrom-Json -AsHashtable
$hooks = Join-Path $PSScriptRoot 'fixtures.ps1'
if ((Get-FileHash -LiteralPath $hooks).Hash -ne $config.hooks_sha256) {
    throw 'Fixture approval mismatch'
}
$target = @{ Distro = 'TSW-Ubuntu'; LinuxUser = $config.user; Repository = $config.repository }

function Invoke-LabFixture([string]$Step) {
    $reply = & $hooks -Step $Step -RunId $RunId -Plan $Plan
    if (!$? -and $LASTEXITCODE) { exit $LASTEXITCODE }
    if ($reply -isnot [hashtable]) { throw 'Expected a single fixture result' }
    return $reply
}

function Get-LabRouteStatus($Label, $Clock) {
    if ($Label -notmatch '^[a-z0-9-]+$') { return 'invalid' }
    $name = "$Label.tsw.local"
    $ips = @([Net.Dns]::GetHostAddresses($name))
    if ($ips.Count -ne 1 -or $ips[0].IPAddressToString -ne '127.0.0.1') { return 'invalid' }
    $seconds = [Math]::Min(10.0, [Math]::Floor((300000 - $Clock.ElapsedMilliseconds) / 1000))
    if ($seconds -lt 1) { return 'expired' }
    $status = curl.exe -q --noproxy '*' --max-time $seconds -s -o NUL -w '%{http_code}' "https://$name/"
    if ($LASTEXITCODE -ne 0) { return 'transport-error' }
    return $status
}

function Test-LabRoutes($Clock = [Diagnostics.Stopwatch]::StartNew()) {
    if (!$config.routes.Count) { return $false }
    $cold = $Scenario -in 'wsl_restart','logon','reboot'
    do {
        $ready = $true
        foreach ($route in $config.routes.GetEnumerator()) {
            $status = Get-LabRouteStatus $route.Key $Clock
            if ($Clock.ElapsedMilliseconds -ge 300000) { return $false }
            if ($status -eq [string]$route.Value) { continue }
            if (!$cold -or $status -notin '502','503','504') { return $false }
            $ready = $false
        }
        if ($ready) { return $true }
        if ($Clock.ElapsedMilliseconds -ge 290000) { return $false }
        Start-Sleep -Seconds 10
    } while ($Clock.ElapsedMilliseconds -lt 300000)
    return $false
}

function Invoke-LabSetup([hashtable]$Options) {
    $binding = if ($Options.ContainsKey('Provision')) { @{} } else { $target }
    & ./setup_wsl.ps1 @binding @Options *> $null
    if ($LASTEXITCODE -ne 0) { throw 'Setup failed' }
}

function Invoke-LabAction {
    switch ($Scenario) {
        'provision' {
            Invoke-LabSetup @{
                Provision = $true; ApproveProvision = $true
                UbuntuImage = $config.image; UbuntuSha256 = $config.image_sha256
            }
            return Invoke-LabFixture 'stage-and-bind'
        }
        'prepare' {
            Invoke-LabSetup @{ PreviewLinux = $true }
            Invoke-LabSetup @{ PrepareLinux = $true }
            return Invoke-LabFixture 'confirm-environment'
        }
        'wsl_restart' {
            wsl.exe --terminate TSW-Ubuntu *> $null
            if ($LASTEXITCODE -ne 0) { throw 'Guest stop failed' }
            return Invoke-LabFixture 'documented-start'
        }
        default { return Invoke-LabFixture "act-$Scenario" }
    }
}

trap {
    if ($_.Exception.Message -eq 'WSL12_BLOCKED') { exit 2 }
    break
}
switch ($Phase) {
    'Baseline' { $result = Invoke-LabFixture 'baseline' }
    'Act' {
        $result = Invoke-LabAction
        if ($result.ok -isnot [bool] -or !$result.ok) { throw 'Action incomplete' }
    }
    'Observe' {
        $result = Invoke-LabFixture "observe-$Scenario"
        if ($Scenario -in 'resume','repeat','wsl_restart','logon','reboot','fault','source_baseline','upgrade','recover_upgrade') {
            $result.routes = Test-LabRoutes
        }
    }
}
if ($Phase -ne 'Act') { $result | ConvertTo-Json -Compress -Depth 4 }
