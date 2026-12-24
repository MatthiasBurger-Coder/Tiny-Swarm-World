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
    if ($reply -isnot [hashtable]) { throw 'Expected a single fixture result' }
    return $reply
}

function Test-LabRoutes {
    foreach ($route in $config.routes.GetEnumerator()) {
        if ($route.Key -notmatch '^[a-z0-9-]+$') { return $false }
        $name = "$($route.Key).tsw.local"
        $ips = @([Net.Dns]::GetHostAddresses($name))
        if ($ips.Count -ne 1 -or $ips[0].IPAddressToString -ne '127.0.0.1') { return $false }
        $status = curl.exe -q --noproxy '*' --max-time 10 -s -o NUL -w '%{http_code}' "https://$name/"
        if ($LASTEXITCODE -ne 0 -or $status -ne [string]$route.Value) { return $false }
    }
    return $config.routes.Count -gt 0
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

switch ($Phase) {
    'Baseline' { $result = Invoke-LabFixture 'baseline' }
    'Act' {
        $result = Invoke-LabAction
        if ($result.ok -isnot [bool] -or !$result.ok) { throw 'Action incomplete' }
    }
    'Observe' {
        $result = Invoke-LabFixture "observe-$Scenario"
        if ($result.ContainsKey('nodes')) {
            $result.routes = Test-LabRoutes
            $result.nodes = $result.nodes -is [int] -and $result.nodes -eq 3
            $result.replicas = $result.ready -is [int] -and $result.ready -eq $config.replicas -and $config.replicas -gt 0
            $result.networks = $result.detached -is [int] -and $result.detached -eq 0
        }
    }
}
$result | ConvertTo-Json -Compress -Depth 4
