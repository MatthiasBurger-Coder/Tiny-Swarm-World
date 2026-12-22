#requires -Version 7.3
# Windows owner account. Check-only unless -Apply is present.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_.-]*$')][string]$Distro,
    [Parameter(Mandatory)][ValidatePattern('^[a-z_][a-z0-9_-]*$')][string]$LinuxUser,
    [Parameter(Mandatory)][ValidatePattern('^/[a-zA-Z0-9._/-]+$')][string]$Repository,
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{64}$')][string]$CaSha256,
    [Parameter(Mandatory)][ValidatePattern('^[a-f0-9]{64}$')][string]$CrlSha256,
    [ValidatePattern('^/[a-zA-Z0-9._/-]+$')][string]$TlsRoot,
    [switch]$Apply,
    [switch]$TrustMachineRoot,
    [ValidateRange(1,900)][int]$TimeoutSeconds = 300
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/setup_adapters.ps1"
. "$PSScriptRoot/provision.ps1"
. "$PSScriptRoot/provision_adapters.ps1"

function Get-TswDigest([byte[]]$Data) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($Data))).Replace('-','').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Get-TswBundle {
    $cmd = @('-d',$Distro,'-u',$LinuxUser,'--cd',$Repository,'--exec','/usr/bin/python3','-I','-S','-B',
        'modules/tsw_windows_wsl/access_runtime.py','--export','--distro',$Distro,'--ca-sha256',$CaSha256.ToLowerInvariant())
    if ($TlsRoot) { $cmd += @('--tls-root',$TlsRoot) }
    $lines = & wsl.exe @cmd
    if ($LASTEXITCODE -ne 0 -or @($lines).Count -ne 1) { throw 'WSL public export failed' }
    $bundle = $lines | ConvertFrom-Json
    if ($bundle.distro -cne $Distro -or $bundle.crl_sha256 -ne $CrlSha256) { throw 'Unexpected guest or CRL' }
    return $bundle
}

function Confirm-TswRoute([string]$Guest) {
    if ((Get-Service TinySwarmWorldWslBridge).Status -ne 'Running') { throw 'Bridge is not running' }
    $rules = netsh.exe interface portproxy show v4tov4
    $matches443 = @($rules | Where-Object { $_ -match '^\s*\S+\s+443\s+' })
    if ($LASTEXITCODE -ne 0 -or $matches443.Count -ne 1 -or
        $matches443[0] -notmatch ('^\s*127\.0\.0\.1\s+443\s+' + [regex]::Escape($Guest) + '\s+443\s*$')) {
        throw 'Expected a single Windows loopback 443 mapping to the selected guest'
    }
    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort 443)
    if ($listeners.Count -ne 1 -or $listeners[0].LocalAddress -ne '127.0.0.1') { throw 'Unexpected Windows listener' }
    foreach ($service in $expected.Keys) {
        $ips = @([Net.Dns]::GetHostAddresses("$service.tsw.local") | ForEach-Object { $_.IPAddressToString })
        if ($ips.Count -ne 1 -or $ips[0] -ne '127.0.0.1') { throw "Unexpected DNS for $service" }
    }
    $client = [Net.Sockets.TcpClient]::new()
    try {
        $pending = $client.BeginConnect($Guest,54443,$null,$null)
        [void]$pending.AsyncWaitHandle.WaitOne(2500)
        if ($client.Connected) { throw 'Direct access to internal TCP 54443 is open' }
    } finally { $client.Dispose() }
}

function Test-TswRoot($Cert) {
    foreach ($location in 'CurrentUser','LocalMachine') {
        $path = "Cert:\$location\Root\$($Cert.Thumbprint)"
        if (Test-Path -LiteralPath $path) {
            if ((Get-TswDigest (Get-Item -LiteralPath $path).RawData) -ne $CaSha256) { throw 'Root mismatch' }
            return $true
        }
    }
    return $false
}

function Test-TswCrl([string]$Thumbprint) {
    $out = Join-Path $env:TEMP ([guid]::NewGuid().ToString() + '.crl')
    try {
        $null = certutil.exe -user -store CA $Thumbprint $out
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $out -PathType Leaf)) { return $false }
        if ((Get-TswDigest ([IO.File]::ReadAllBytes($out))) -ne $CrlSha256) { throw 'Stored CRL mismatch' }
        return $true
    } finally { if (Test-Path -LiteralPath $out) { Remove-Item -LiteralPath $out } }
}

function Set-TswTrust([byte[]]$RootBytes, [byte[]]$CrlBytes) {
    if ((Get-TswDigest $RootBytes) -ne $CaSha256 -or (Get-TswDigest $CrlBytes) -ne $CrlSha256) {
        throw 'Public material differs from the approved SHA-256 values'
    }
    $cert = [Security.Cryptography.X509Certificates.X509Certificate2]::new($RootBytes)
    if ($cert.HasPrivateKey -or $cert.Subject -ne 'CN=Tiny Swarm World Local CA' -or
        $cert.Subject -ne $cert.Issuer -or $cert.NotAfter -le (Get-Date)) { throw 'Unexpected test root' }
    $sha = [Security.Cryptography.SHA1]::Create()
    try { $id = ([BitConverter]::ToString($sha.ComputeHash($CrlBytes))).Replace('-','') }
    finally { $sha.Dispose() }
    $hasRoot = Test-TswRoot $cert
    $hasCrl = Test-TswCrl $id
    Write-Output "Root thumbprint=$($cert.Thumbprint) present=$hasRoot. CRL store ID=$id present=$hasCrl"
    if (-not $hasCrl) {
        $inventory = certutil.exe -user -store CA
        if ($LASTEXITCODE -ne 0 -or ($inventory -match 'Tiny Swarm World')) {
            throw 'Cannot establish a clean user CRL store. Review issuer history before replacing a list.'
        }
    }
    if (-not $Apply -and (-not $hasRoot -or -not $hasCrl)) { throw 'Trust incomplete. Review before -Apply.' }
    if (-not $hasRoot) {
        $location = if ($TrustMachineRoot) { 'LocalMachine' } else { 'CurrentUser' }
        $store = [Security.Cryptography.X509Certificates.X509Store]::new('Root',$location)
        try { $store.Open('ReadWrite'); $store.Add($cert) } finally { $store.Close() }
        if (-not (Test-TswRoot $cert)) { throw 'Root import could not be verified' }
        Write-Output "Added verified root to $location"
    }
    if (-not $hasCrl) {
        $temp = Join-Path $env:TEMP ([guid]::NewGuid().ToString() + '.crl')
        try {
            [IO.File]::WriteAllBytes($temp,$CrlBytes)
            $null = certutil.exe -user -addstore CA $temp
            if ($LASTEXITCODE -ne 0 -or -not (Test-TswCrl $id)) { throw 'User CRL import failed' }
            Write-Output 'Added verified CRL to CurrentUser\CA'
        } finally { if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp } }
    }
}

function Confirm-TswChain([string]$Name, [string]$LeafDigest) {
    $tcp = [Net.Sockets.TcpClient]::new($name,443)
    $stream = [Net.Security.SslStream]::new($tcp.GetStream(),$false)
    $chain = [Security.Cryptography.X509Certificates.X509Chain]::new()
    try {
        $stream.ReadTimeout = 10000
        $stream.WriteTimeout = 10000
        $stream.AuthenticateAsClient($name)
        $leaf = [Security.Cryptography.X509Certificates.X509Certificate2]::new($stream.RemoteCertificate)
        $chain.ChainPolicy.RevocationMode = 'Online'
        $chain.ChainPolicy.RevocationFlag = 'ExcludeRoot'
        if (-not $chain.Build($leaf)) {
            throw "Online chain check failed: $($chain.ChainStatus.Status -join ',')"
        }
        if ($chain.ChainElements.Count -ne 2 -or (Get-TswDigest $leaf.RawData) -ne $LeafDigest -or
            (Get-TswDigest $chain.ChainElements[1].Certificate.RawData) -ne $CaSha256) { throw 'Unexpected TLS chain' }
    } finally { $chain.Dispose(); $stream.Dispose(); $tcp.Dispose() }
}

function Confirm-TswServices {
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        $failed = @()
        foreach ($service in $expected.Keys) {
            Confirm-TswChain "$service.tsw.local" $bundle.leaf_sha256
            $code = curl.exe -q --noproxy '*' --connect-timeout 4 --max-time 10 -sS -o NUL -w '%{http_code}' "https://$service.tsw.local/"
            $rc = $LASTEXITCODE
            Write-Output "$service curl=$rc HTTP=$code"
            if ($rc -ne 0) { throw "Transport or TLS failure for $service" }
            if ([int]$code -ne $expected[$service]) { $failed += $service }
        }
        if ($failed.Count -gt 0) { Start-Sleep -Seconds 10 }
    } while ($failed.Count -gt 0 -and (Get-Date) -lt $deadline)
    if ($failed.Count -gt 0) { throw "Routes not ready: $failed" }
}

if ($TrustMachineRoot -and -not $Apply) { throw 'Machine trust requires -Apply and explicit approval' }
if ($env:OS -ne 'Windows_NT') { throw 'Run on the Windows host' }
$expected = @{portainer=200; nexus=200; infisical=200; 'service-access'=200; traefik=401}
$target = @{ Distro = $Distro; LinuxUser = $LinuxUser; Repository = $Repository }
$inventory = Get-TswGuestInventory
Assert-TswOwnedGuest $inventory $inventory.Record
if ($inventory.Record.Status -cne 'verified' -or $inventory.Record.Distro -cne $Distro -or
    $inventory.Record.LinuxUser -cne $LinuxUser) {
    throw 'Require the verified dedicated guest and operator from provisioning'
}
$revision = Get-TswWindowsRevision
if (!(Test-TswRunningGuest $target) -or !(Test-TswGuestCheckout $target $revision)) {
    throw 'Require a running guest, matching revision and verified bridge ownership before trust changes'
}
$curlVersion = curl.exe -q --version
if ($LASTEXITCODE -or !($curlVersion -match 'Schannel')) { throw 'Windows Schannel curl required' }
$bundle = Get-TswBundle
Confirm-TswRoute $bundle.guest
Set-TswTrust ([Convert]::FromBase64String($bundle.ca)) ([Convert]::FromBase64String($bundle.crl))
Confirm-TswServices
Confirm-TswRoute $bundle.guest
Write-Output "Windows HTTPS verified at $revision. CRL next update $($bundle.expires)"
