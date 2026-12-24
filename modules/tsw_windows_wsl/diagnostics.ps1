# Admit only fixed findings and typed measurements to either output format.
function Get-TswBridgeRoute {
    $service = @(Get-CimInstance Win32_Service -Filter "Name='TinySwarmWorldWslBridge'" -OperationTimeoutSec 10)
    $rules = & "$env:SystemRoot/System32/netsh.exe" interface portproxy show v4tov4 2>$null
    if ($LASTEXITCODE) { throw 'Inventory' }
    $https = @($rules | Where-Object { $_ -match '^\s*\S+\s+443\s+' })
    $listeners = @([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() |
        Where-Object Port -eq 443)
    return Resolve-TswBridgeRoute $service $https $listeners
}

function Resolve-TswBridgeRoute($Service, $Https, $Listeners) {
    if ($listeners.Count -gt 1 -or ($listeners.Count -and
        ($listeners[0].Address.ToString() -ne '127.0.0.1' -or !$https.Count -or !$service.Count))) {
        return @{ Status = 'conflict' }
    }
    if (!$service.Count) { return @{ Status = 'missing' } }
    if ($service[0].State -ne 'Running') { return @{ Status = 'inactive' } }
    if ($https.Count -ne 1 -or !$listeners.Count -or
        $https[0] -notmatch '^\s*127\.0\.0\.1\s+443\s+([\d.]+)\s+443\s*$') {
        return @{ Status = 'stale' }
    }
    return @{ Status = 'mapped'; Address = $Matches[1] }
}

function Get-TswAccessStatus($Service) {
    $name = "$Service.tsw.local"
    $ips = @([Net.Dns]::GetHostAddresses($name))
    if ($ips.Count -ne 1 -or $ips[0].ToString() -ne '127.0.0.1') { return 'dns' }
    $code = & "$env:SystemRoot/System32/curl.exe" -q --noproxy '*' --resolve "$($name):443:127.0.0.1" `
        --connect-timeout 4 --max-time 10 -s -o NUL -w '%{http_code}' "https://$name/"
    if ($LASTEXITCODE -in 51,58,60,77,83,90,91) { return 'certificate' }
    if ($LASTEXITCODE -eq 35) { return 'tls' }
    if ($LASTEXITCODE) { return 'network' }
    if ($code -in '502','503','504') { return 'warmup' }
    $expected = if ($Service -eq 'traefik') { '401' } else { '200' }
    if ($code -ne $expected) { return 'http' }
    return 'ready'
}

function Get-TswCheckpointStatus($Plan, $Adapters, $Revision, $Registration, $Stage) {
    $root = & $Adapters.StateRoot
    if (!(Test-Path -LiteralPath $root -ErrorAction Stop)) { return 'absent' }
    if ((Get-Item -LiteralPath $root -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Link' }
    $path = Join-Path $root "$($Plan.Distro).$Stage.json"
    if (!(Test-Path -LiteralPath $path -ErrorAction Stop)) { return 'absent' }
    $item = Get-Item -LiteralPath $path -Force
    if ($item.Length -gt 8192 -or $item.Attributes -band [IO.FileAttributes]::ReparsePoint) { return 'stale' }
    $raw = [IO.File]::ReadAllText($path)
    $record = Get-TswCheckpointRecord $Plan $Revision $Registration $Stage
    foreach ($phase in 'started','returned') {
        $record.Phase = $phase
        if ($raw.Equals((ConvertTo-Json $record -Compress))) { return $phase }
    }
    return 'stale'
}

function Get-TswMeasurement($Value, [switch]$Version) {
    if ($Version -and $Value -is [string] -and $Value -cmatch '^[0-9]{1,5}(\.[0-9]{1,5}){1,3}\z') { return $Value }
    if (!$Version -and $Value -is [ValueType] -and "$Value" -cmatch '^[0-9]{1,19}\z') { return [long]$Value }
    return 'unknown'
}

function Add-TswDiagnostic($Report, $Layer, $Finding, $Action) {
    $Report.Findings.Add([ordered]@{ Layer = $Layer; Finding = $Finding; Action = $Action })
}

function Read-TswDiagnosticSnapshot($Plan, $Adapters, $Report) {
    $stage = 'Windows checkout'
    $action = 'setup_adapters.ps1 - inspect Windows Git root, revision and local changes.'
    try {
        $pin = & $Adapters.Revision
        if ($pin -isnot [string] -or $pin -cnotmatch '^[0-9a-f]{40}\z') { throw 'Revision' }
        $Report.Revision = $pin
        $stage = 'Windows inventory'
        $action = 'host_facts.ps1 - check CIM permissions and run -Preflight.'
        $facts = & $Adapters.Facts
        $hostReport = Get-TswHostReport $facts (& $Adapters.Baseline)
        foreach ($key in 'Build','CpuThreads','MemoryBytes','FreeDiskBytes') {
            $Report.Windows[$key] = Get-TswMeasurement $facts[$key]
        }
        $Report.Windows.WslVersion = Get-TswMeasurement $facts.WslVersion -Version
        foreach ($check in $hostReport.Checks) {
            if ($check.Status -eq 'blocker') {
                Add-TswDiagnostic $Report Windows $check.Check "host_preflight.ps1 - $($check.Remediation)"
            }
        }
        $stage = 'WSL registration'
        $action = 'session_registration.ps1 - check the selected WSL2 registration and operator permissions.'
        $registration = & $Adapters.Registration $Plan
        if (!$registration) { throw 'Registration' }
        $stage = 'WSL unavailable'
        $action = 'setup_adapters.ps1 - inspect wsl.exe --list --verbose and keep the selected guest running.'
        $running = & $Adapters.Running $Plan
        if ($running -isnot [bool] -or !$running) { throw 'Stopped' }
        $stage = 'Windows checkpoint'
        $action = 'checkpoint.ps1 - inspect state permissions and compare registration, checkout and revision.'
        foreach ($phase in 'prepare','install') {
            $state = Get-TswCheckpointStatus $Plan $Adapters $pin $registration $phase
            $Report.Windows[$phase] = $state
            if ($state -eq 'stale') { Add-TswDiagnostic $Report Windows "stale $phase checkpoint" $action }
            if ($state -eq 'started') {
                Add-TswDiagnostic $Report Linux "incomplete $phase handoff" 'stages.py - inspect the last adapter exit and Linux journal before retrying.'
            }
        }
        $stage = 'Windows bridge'
        $action = 'windows_access.ps1 - inspect bridge service, loopback listener and 443 portproxy ownership.'
        $route = & $Adapters.Bridge
        $status = @('missing','inactive','conflict','stale','mapped') | Where-Object { $_ -ceq $route.Status }
        if (!$status) { throw 'Route' }
        if ($status -ne 'mapped') { Add-TswDiagnostic $Report Windows "bridge $status" $action }
        $stage = 'Windows session'
        $action = 'windows_session.ps1 - inspect task ownership, distribution and bridge configuration.'
        if ($status -eq 'mapped') {
            $session = & $Adapters.Session $Plan
            if ($session -isnot [bool] -or !$session) { throw 'Session' }
        }
        $stage = 'Linux preparation'
        $action = 'stages.py - inspect operator permissions, ext4 checkout, matching revision and install-venv.'
        $id = [guid]::NewGuid().ToString('N')
        $guest = ConvertFrom-Json -AsHashtable -NoEnumerate -InputObject (& $Adapters.GuestReport $Plan $pin $id)
        if ($guest -isnot [hashtable] -or $guest.check_id -isnot [string] -or $guest.check_id -cne $id -or
            $guest.event -isnot [string] -or $guest.address -isnot [string]) { throw 'Challenge' }
        $Report.Linux.Identity = 'selected WSL2 registration, user and ext4 checkout matched'
        foreach ($key in 'ubuntu','python') { $Report.Linux[$key] = Get-TswMeasurement $guest[$key] -Version }
        foreach ($key in 'threads','memory','free') { $Report.Linux[$key] = Get-TswMeasurement $guest[$key] }
        foreach ($unit in 'systemd','incus') {
            $Report.Linux[$unit] = $guest[$unit] -is [bool] -and $guest[$unit]
            if (!$Report.Linux[$unit]) {
                Add-TswDiagnostic $Report Linux $unit 'stages.py - inspect PID 1 and systemctl status incus.service.'
            }
        }
        $recovery = 'absent','committed','recover','complete-marker','blocked' | Where-Object { $_ -ceq $guest.recovery }
        $nodes = 'unchecked','running','startup','identity','unavailable' | Where-Object { $_ -ceq $guest.nodes }
        if (!$nodes -or !$recovery) { throw 'Invalid state' }
        if (($recovery -eq 'committed' -and $Report.Linux.incus) -ne ($nodes -ne 'unchecked')) {
            throw 'Inconsistent node state'
        }
        $Report.Linux.Recovery = $recovery
        $Report.Linux.Nodes = $nodes
        if ($recovery -notin 'absent','committed') {
            Add-TswDiagnostic $Report Linux "recovery $recovery" 'recovery.py - preserve the original journal and compare creation intent with the manifest.'
        }
        if ($nodes -notin 'unchecked','running') {
            Add-TswDiagnostic $Report Linux "nodes $nodes" 'session_nodes.py - inspect Incus socket access, node identities and startup status.'
        }
        if (!$guest.address) {
            Add-TswDiagnostic $Report Linux 'network unavailable' 'diagnostics.py - inspect eth0 and the guest IPv4 address.'
            return
        }
        if ($status -ne 'mapped') { return }
        if ($route.Address -cne $guest.address) {
            Add-TswDiagnostic $Report Windows 'stale mapping' 'windows_access.ps1 - compare portproxy destination with eth0.'
            return
        }
        if (!(Test-TswVerificationEvent $guest.event $id)) {
            Add-TswDiagnostic $Report Linux 'preparation adapter unverified' 'experimental.py - inspect binding, bridge heartbeat and all ingress mappings.'
            return
        }
        $Report.Windows.Bridge = 'verified'
        if ($recovery -ne 'committed' -or $nodes -notin 'running','unavailable') { return }
        $Report.AccessStatus = 'probed'
        $stage = 'Application access'
        foreach ($service in 'portainer','nexus','infisical','service-access','traefik') {
            $action = 'windows_access.ps1 - inspect loopback DNS and network reachability.'
            $result = & $Adapters.Access $service
            $reason = 'ready','dns','certificate','tls','network','warmup','http' | Where-Object { $_ -ceq $result }
            if (!$reason) { throw 'Response' }
            $Report.Access[$service] = $reason
            if ($reason -eq 'ready') { continue }
            if ($reason -in 'certificate','tls') { $action = 'windows_access.ps1 - inspect certificate name, expiry, trust chain and CRL.' }
            if ($reason -in 'warmup','http') { $action = 'session_services.py - inspect replicas and retry after startup. Persistent errors require service review.' }
            Add-TswDiagnostic $Report Application "$service $reason" $action
        }
    } catch [UnauthorizedAccessException] {
        Add-TswDiagnostic $Report $stage 'permission denied' $action
    } catch {
        Add-TswDiagnostic $Report $stage 'unavailable' $action
    }
}

function Invoke-TswDiagnosis($Plan, $Adapters) {
    $report = [ordered]@{
        Windows = [ordered]@{}; Linux = [ordered]@{}; Access = [ordered]@{}; AccessStatus = 'skipped'
        Findings = [Collections.Generic.List[object]]::new()
    }
    Read-TswDiagnosticSnapshot $Plan $Adapters $report
    $code = [int]($report.Findings.Count -gt 0)
    if ($Plan.SanitizedReport) { return @{ Code = $code; Report = $report } }
    $message = @(
        "HTTPS $($report.AccessStatus)"
        foreach ($layer in 'Windows','Linux','Access') {
            "$layer " + (($report[$layer].GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join ' ')
        }
        foreach ($item in $report.Findings) { "$($item.Layer) $($item.Finding). $($item.Action)" }
    )
    return @{ Code = $code; Message = $message -join [Environment]::NewLine }
}
