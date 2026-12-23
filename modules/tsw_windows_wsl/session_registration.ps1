function Assert-TswProtectedPath($Path) {
    $item = Get-Item -LiteralPath $Path -Force
    $acl = Get-Acl -LiteralPath $Path
    $trusted = 'S-1-5-18','S-1-5-32-544'
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint -or
        $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -notin $trusted) {
        throw 'Expected an administrator-owned physical path'
    }
    foreach ($rule in $acl.Access) {
        if ($rule.AccessControlType -eq 'Allow' -and
            $rule.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -notin $trusted -and
            ([int]$rule.FileSystemRights -band (-bnot 0x1200a9))) { throw 'Unexpected write access' }
    }
}

function Assert-TswInventoryProtection {
    $root = 'C:\ProgramData\TinySwarmWorld'
    foreach ($path in $root,"$root\SessionInventory","$root\SessionInventory\result.json") {
        Assert-TswProtectedPath $path
    }
}

function Assert-TswSessionRegistration([object[]]$Entries, [string]$Distro) {
    # Lxss may include metadata keys alongside the distribution registrations.
    $guests = @($Entries | Where-Object {
        $_.PSObject.Properties['DistributionName'] -and $_.DistributionName -ceq $Distro
    })
    if ($guests.Count -ne 1 -or !$guests[0].PSObject.Properties['Version'] -or $guests[0].Version -ne 2) {
        throw 'Expected one registered WSL2 distribution for this owner'
    }
}

function Get-TswUpdateTask([string]$TaskName) {
    $tasks = @(Get-ScheduledTask -ErrorAction Stop | Where-Object TaskName -eq $TaskName)
    if (!$tasks.Count) { return }
    if ($tasks.Count -ne 1 -or $tasks[0].TaskPath -cne '\') {
        throw 'Ambiguous session task registration'
    }
    return $tasks[0]
}

function Get-TswUpdateSnapshot([object[]]$Entries, [string]$Distro, $Task) {
    Assert-TswSessionRegistration $Entries $Distro
    $guest = $Entries | Where-Object {
        $_.PSObject.Properties['DistributionName'] -and $_.DistributionName -ceq $Distro
    }
    $id = [guid]$guest.PSChildName
    if ($id -eq [guid]::Empty) { throw 'Missing distribution identity' }
    $identity = "$id|absent"
    if ($null -ne $Task) {
        $xml = Export-ScheduledTask -TaskPath '\' -TaskName $Task.TaskName -ErrorAction Stop
        if ($xml -isnot [string] -or [string]::IsNullOrWhiteSpace($xml) -or !$Task.State) {
            throw 'Cannot inspect session task'
        }
        $identity = "$id|$($Task.State)|$xml"
    }
    return [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($identity)))
}

function Assert-TswSessionConsent([bool]$Apply, [bool]$StartNodes, [bool]$ApproveRootObservations) {
    if (($StartNodes -or $ApproveRootObservations) -and !($Apply -and $StartNodes -and $ApproveRootObservations)) {
        throw 'Node startup requires -Apply -StartNodes -ApproveRootObservations'
    }
}

function Set-TswSessionResult($Path, $Digest, [ValidateSet('preflight-unverified','nodes-unverified','nodes-verified','services-unverified','services-verified')]$Result) {
    $time = [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ', [cultureinfo]::InvariantCulture)
    Write-TswCheckpoint $Path "$Digest $time $Result" $true
}

function Get-TswSessionResult($Path, $Digest, [switch]$Services) {
    # Diagnostic only. Neither setup nor session admission trusts this file.
    $unknown = 'Last session check unavailable.'
    try {
        $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
        if ($item.Length -gt 160 -or $item.Attributes -band [IO.FileAttributes]::ReparsePoint) { return $unknown }
        $allowed = if ($Services) { 'services-unverified|services-verified' } else { 'preflight-unverified|nodes-unverified|nodes-verified' }
        $pattern = '^' + [regex]::Escape($Digest) + ' ([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z) (' + $allowed + ')\z'
        if ([IO.File]::ReadAllText($Path) -cmatch $pattern) {
            return "Last session check at $($Matches[1]) reported $($Matches[2])."
        }
    } catch { return $unknown }
    return $unknown
}

function Test-TswServiceRoutes {
    foreach ($name in 'portainer','nexus','infisical','service-access','traefik','swagger') {
        $hostName = "$name.tsw.local"
        $addresses = @([Net.Dns]::GetHostAddresses($hostName))
        if ($addresses.Count -ne 1 -or $addresses[0].IPAddressToString -ne '127.0.0.1') { return $false }
        $path = if ($name -eq 'swagger') { '/status' } else { '/' }
        $expected = if ($name -eq 'traefik') { '401' } else { '200' }
        $code = & "$env:SystemRoot/System32/curl.exe" -q --noproxy '*' -s --max-time 6 -o NUL -w '%{http_code}' `
            --resolve "${hostName}:443:127.0.0.1" "https://$hostName$path"
        if ($LASTEXITCODE -or $code -cne $expected) { return $false }
    }
    return $true
}
