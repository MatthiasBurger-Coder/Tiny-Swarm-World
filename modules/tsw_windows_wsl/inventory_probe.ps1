# Windows PowerShell. Installed under the protected TSW directory by inventory_task.ps1.
# No checkout, guest command, user-supplied path or request file is executed here.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$env:PSModulePath = "$PSHOME\Modules"
$env:Path = "$env:SystemRoot\System32;$env:SystemRoot;$PSHOME"
$env:TEMP = $env:TMP = $PSScriptRoot
Set-Location -LiteralPath $PSScriptRoot
$bundle = [IO.Path]::GetFullPath("$PSScriptRoot\..\WslBridge\bundle")
$files = @{
    'tws-wsl-bridge.ps1' = '48C87AB89FBC7D9D10E4224DD7518B7D71B44FD4943CD2210E8BF78AD576BA96'
    'tws-wsl-bridge-service.ps1' = 'CBB30B1039399A89CA8527D497B6E84BF84F7295B8BE2A9B8046B7FFD038A1E5'
    'ports.yaml' = '80DF9F74D029110C4464FFE73BDFECA3D7AE4A38F152BA7F7502FFAE2AA8C9C1'
}
foreach ($name in $files.Keys) {
    if ((Get-FileHash -LiteralPath "$bundle\$name").Hash -cne $files[$name]) { throw 'Unexpected bridge bundle' }
}
$config = "$bundle\tws-wsl-bridge.config.json"
if ((Get-FileHash -LiteralPath $config).Hash -cne '__CONFIG_HASH__') { throw 'Bridge configuration changed' }
$distro = (Get-Content -LiteralPath $config -Raw | ConvertFrom-Json).distro
$session = [Diagnostics.Process]::GetCurrentProcess().SessionId
$login = Get-CimInstance Win32_Process -Filter "Name='winlogon.exe' AND SessionId=$session"
$epoch = $login.CreationDate.ToUniversalTime().Ticks
$path = "$PSScriptRoot\result.json"
if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path }
foreach ($attempt in 1..16) {
    try {
        $state = Get-Content -LiteralPath "$bundle\..\bridge-state.json" -Raw | ConvertFrom-Json
        $ip = [ipaddress]::Parse($state.wslIp)
        if ($ip.AddressFamily -ne 'InterNetwork' -or $state.agentStatus -ne 'ready') { throw 'Bridge pending' }
        $started = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        $raw = & "$bundle\tws-wsl-bridge.ps1" -Action inventory -ConfigPath $config -Distro $distro `
            -PortRegistryPath "$bundle\ports.yaml" -ObservedAddress $ip.IPAddressToString
        $result = $raw | ConvertFrom-Json
        if ($result.bridge_ready -ne $true -or $result.blockers.Count -or $result.action) { throw 'Bridge unavailable' }
        $proof = [ordered]@{
            Started = $started
            Logon = "$session-$epoch"
            Inventory = $result | Select-Object schema_version,distro,observed_address,ownership,routing_ready,agent_ready,bridge_ready,action,blockers,fingerprint
        }
        [IO.File]::WriteAllText("$path.tmp", ($proof | ConvertTo-Json -Compress -Depth 4))
        $acl = Get-Acl -LiteralPath "$path.tmp"
        $acl.SetOwner([Security.Principal.SecurityIdentifier]::new('S-1-5-32-544'))
        Set-Acl -LiteralPath "$path.tmp" -AclObject $acl
        [IO.File]::Move("$path.tmp", $path)
        exit 0
    } catch { Start-Sleep -Seconds 5 }
}
exit 1
