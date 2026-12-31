function Get-TswRegistrationId([string]$Distro) {
    $entries = @(Get-ChildItem 'HKCU:/Software/Microsoft/Windows/CurrentVersion/Lxss' |
        ForEach-Object { Get-ItemProperty -LiteralPath $_.PSPath })
    Assert-TswSessionRegistration $entries $Distro
    $guest = $entries | Where-Object {
        $_.PSObject.Properties['DistributionName'] -and $_.DistributionName -ceq $Distro
    }
    return ([guid]$guest.PSChildName).ToString('D')
}

function Open-TswSetupLock($Root) {
    $directory = [IO.Directory]::CreateDirectory($Root)
    if ($directory.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected state link' }
    return [IO.File]::Open((Join-Path $Root 'setup.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
}

function Write-TswCheckpoint($Path, $Content, [bool]$Replace) {
    $temp = "$Path.$([guid]::NewGuid()).tmp"
    try {
        $file = [IO.File]::Open($temp, 'CreateNew', 'Write', 'None')
        try {
            $bytes = [Text.Encoding]::UTF8.GetBytes($Content)
            $file.Write($bytes, 0, $bytes.Length)
            $file.Flush($true)
        } finally { $file.Dispose() }
        [IO.File]::Move($temp, $Path, $Replace)
    } finally { [IO.File]::Delete($temp) }
}

function Get-TswCheckpointRecord($Plan, $Revision, $Id, $Stage) {
    return [ordered]@{
        Version = 1; Distro = $Plan.Distro; Registration = $Id; LinuxUser = $Plan.LinuxUser
        Repository = $Plan.Repository; Revision = $Revision; Stage = $Stage; Phase = 'started'
    }
}

function Invoke-TswHandoff($Plan, $Adapters, $Revision) {
    $root = & $Adapters.StateRoot
    $lock = Open-TswSetupLock $root
    try {
        $id = & $Adapters.Registration $Plan
        if (!$id) { throw 'Unknown registration' }
        if ($Plan['Guided']) {
            Assert-TswGuidedTarget $Plan $Adapters (& $Adapters.Revision)
            if ($id -cne $Plan.Registration -or $Revision -cne $Plan.Approval.Revision) { throw 'Target changed' }
        }
        $stage = if ($Plan.Mode -eq 'PrepareLinux') { 'prepare' } else { 'install' }
        if ($Plan['Guided'] -and $stage -eq 'install' -and
            (Get-TswCheckpointStatus $Plan $Adapters $Revision $id prepare) -ne 'returned') {
            throw 'Preparation changed'
        }
        $path = Join-Path $root "$($Plan.Distro).$stage.json"
        $record = Get-TswCheckpointRecord $Plan $Revision $id $stage
        $started = ConvertTo-Json $record -Compress
        $record.Phase = 'returned'
        $returned = ConvertTo-Json $record -Compress
        $exists = Test-Path -LiteralPath $path
        if ($exists) {
            $item = Get-Item -LiteralPath $path -Force
            if ($item.Length -gt 8192 -or $item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw 'Unsafe checkpoint'
            }
            # Compare the entire canonical record, including field types and duplicate keys.
            $raw = [IO.File]::ReadAllText($path)
            if (!$started.Equals($raw) -and !$returned.Equals($raw)) { throw 'Checkpoint mismatch' }
        } elseif ($Plan.Mode -in 'Resume','Repair') {
            throw 'Missing installation handoff'
        }
        if ($Plan['Guided'] -and $stage -eq 'prepare' -and $exists -and $returned.Equals($raw)) {
            return @{ Code = 0; Message = 'Linux preparation already completed.' }
        }
        if ($exists -and $Plan.Mode -eq 'Install' -and $returned.Equals($raw)) {
            $Plan = $Plan.Clone()
            $Plan.Mode = 'Resume'
        }
        & $Adapters.StartBridge $Plan $Revision
        if ((& $Adapters.Registration $Plan) -cne $id) { throw 'Registration changed' }
        if ($stage -eq 'install') {
            $verified = & $Adapters.Verify $Plan $Revision
            if ($verified -isnot [bool] -or !$verified -or (& $Adapters.Registration $Plan) -cne $id) {
                throw 'Stdio bridge or checkout unverified'
            }
        }
        if ($Plan['Guided']) { Assert-TswGuidedTarget $Plan $Adapters (& $Adapters.Revision) }
        if (!$exists -or $stage -eq 'prepare') { Write-TswCheckpoint $path $started $exists }
        $code = & $Adapters.Linux $Plan $Revision
        if ($code -isnot [int] -or (& $Adapters.Registration $Plan) -cne $id) { throw 'Invalid handoff' }
        if ($code -eq 0) {
            if ($Plan['Guided']) { Assert-TswGuidedTarget $Plan $Adapters (& $Adapters.Revision) }
            Write-TswCheckpoint $path $returned $true
        }
        return @{ Code = $code; Message = "$($Plan.Mode) at $Revision exited with $code." }
    } finally { $lock.Dispose() }
}

function Get-TswSessionTarget($Path, $Distro, $Digest, [switch]$Linked) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.Length -gt 8192 -or $item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Unsafe session checkpoint'
    }
    $bytes = [IO.File]::ReadAllBytes($Path)
    if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -cne $Digest) {
        throw 'Session checkpoint changed'
    }
    $raw = [Text.Encoding]::UTF8.GetString($bytes)
    $state = ConvertFrom-Json $raw -AsHashtable
    $plan = New-TswSetupPlan @{
        Diagnose = $true; Distro = $Distro; LinuxUser = $state.LinuxUser; Repository = $state.Repository
    }
    if ($plan.Code -or $state.Revision -cnotmatch '^[a-f0-9]{40}\z') { throw 'Invalid session target' }
    $plan.Registration = ([guid]$state.Registration).ToString('D')
    $plan.Revision = [string]$state.Revision
    $expected = [ordered]@{
        Version = 1; Distro = $Distro; Registration = $plan.Registration; LinuxUser = [string]$plan.LinuxUser
        Repository = [string]$plan.Repository; Revision = $plan.Revision; Stage = 'install'; Phase = 'returned'
    }
    if ($Linked) {
        $plan.InstallationRepository = $state.InstallationRepository
        $proof = "$($state.Controller) $($state.Correlation)"
        if ($state.Contains('Services')) { $proof += " $($state.Services)" }
        $expected = New-TswSessionLink $plan $plan.Revision $plan.Registration (Get-TswSessionOwnerSid) $proof
        if ($expected.Contains('Services')) { $plan.Services = $expected.Services }
        $plan.Correlation = $expected.Correlation
    }
    if (!$raw.Equals((ConvertTo-Json $expected -Compress))) { throw 'Invalid session checkpoint' }
    return $plan
}

function New-TswSessionLink($Target, $Revision, $Registration, $Owner, $Proof) {
    $legacy = '1780746861b9e09ed3abf4717ee63229a1819a15'
    $current = $Target.InstallationRepository -ceq $Target.Repository
    $controller = if ($current) { $Revision } else { $legacy }
    if ($Revision -cnotmatch '^[a-f0-9]{40}\z' -or $Revision -ceq $legacy -or
        $Proof -isnot [string] -or $Proof -cnotmatch "^$controller ([a-f0-9]{64})(?: ([a-f0-9]{64}))?\z") {
        throw 'Invalid session proof'
    }
    $correlation = $Matches[1]
    $services = $Matches[2]
    $source = New-TswSetupPlan @{
        Diagnose = $true; Distro = $Target.Distro; LinuxUser = $Target.LinuxUser
        Repository = $Target.InstallationRepository
    }
    if ($source.Code -or ($current -and !$services) -or $source.Repository -cne $Target.InstallationRepository) {
        throw 'Invalid session installation or missing service proof'
    }
    $link = [ordered]@{
        Version = 1; Distro = [string]$Target.Distro; Registration = ([guid]$Registration).ToString('D')
        LinuxUser = [string]$Target.LinuxUser; Repository = [string]$Target.Repository
        Revision = [string]$Revision; Stage = 'session'; Owner = [string]$Owner
        InstallationRepository = [string]$source.Repository; Controller = $controller; Correlation = $correlation
    }
    if ($services) { $link.Services = $services }
    return $link
}

function Get-TswSessionOwnerSid {
    return [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
}

function Save-TswSessionLink($Root, $Link, [string]$ApproveDigest) {
    $raw = ConvertTo-Json $Link -Compress
    $bytes = [Text.Encoding]::UTF8.GetBytes($raw)
    if ($bytes.Length -gt 8192) { throw 'Session link too large' }
    $digest = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes))
    $path = Join-Path $Root "$($Link.Distro).session-$digest.json"
    if ($ApproveDigest) {
        if (!$digest.Equals($ApproveDigest)) { throw 'Session preview changed. Review again.' }
        if (Test-Path -LiteralPath $path) {
            $null = Get-TswSessionTarget $path $Link.Distro $digest -Linked
        } else {
            Write-TswCheckpoint $path $raw $false
        }
    }
    return [ordered]@{
        Distro = $Link.Distro; Helper = $Link.Repository; Revision = $Link.Revision
        Installation = $Link.InstallationRepository; Controller = $Link.Controller
        Digest = $digest; Enrolled = [bool]$ApproveDigest
        ServiceRecoveryEligible = $Link.Contains('Services')
        Scope = 'Windows session link only. No installation, repair, task changes or node starts.'
    }
}
