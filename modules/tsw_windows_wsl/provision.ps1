function Invoke-TswFeatureStep($Adapters) {
    $hostReport = Get-TswHostReport (& $Adapters.Facts) (& $Adapters.Baseline)
    $missing = @($hostReport.Checks | Where-Object Status -eq blocker)
    if (!$missing.Count) { return @{ Code = 0; Message = 'Required WSL features already present.' } }
    if (!$hostReport.Facts.Administrator -or ($missing | Where-Object { !$_.CanEnableWithConsent })) {
        return @{ Code = 1; Report = $hostReport }
    }
    # Re-inventory between host mutations, even when Windows reports no restart.
    $feature = $missing[0].Check
    $restart = & $Adapters.Enable $feature
    $next = if ($restart -eq $true) { 'Restart required. Save work and reboot manually.' }
            else { 'Review Windows restart requirements before continuing.' }
    return @{ Code = 1; Message = "Requested $feature. $next Repeat -Preflight." }
}

function Assert-TswOwnedGuest($Inventory, $Record) {
    $guest = $Inventory.Target
    if (!$guest -or !$Record -or $guest.Name -cne 'TSW-Ubuntu' -or $guest.Version -ne 2 -or
        !$guest.Id -or $guest.Id -ne $Record.Id -or $guest.Path -ne $Inventory.ExpectedPath -or
        $Record.Distro -cne 'TSW-Ubuntu' -or $Record.LinuxUser -cne 'tswoperator') {
        throw 'Unowned registration'
    }
}

function Invoke-TswProvision($Plan, $Adapters) {
    $lock = $null
    $stage = 'Inspect Windows features and repeat -Preflight'
    try {
        $lock = Open-TswSetupLock (& $Adapters.StateRoot)
        if ($Plan.Mode -eq 'EnableFeatures') { return Invoke-TswFeatureStep $Adapters }
        $stage = 'Review -PlanResources and apply pending changes separately'
        $resources = Invoke-TswResourcePlan @{ Approved = $false } $Adapters
        if ($resources.Code) { return $resources }
        $allocation = $resources.Report
        if ($allocation.Changes.Count -or !(& $Adapters.ProfileDrive $null)) { throw 'Unready plan' }

        $revision = & $Adapters.Revision
        if ($revision -isnot [string] -or $revision -cnotmatch '^[0-9a-f]{40}\z') { throw 'Unknown revision' }
        $stage = 'Inspect TSW-Ubuntu ownership, registration and previous provisioning state'
        $inventory = & $Adapters.Inventory
        $record = $inventory.Record
        if (!$inventory.Target -and !$record) {
            $stage = 'Check -UbuntuImage, approved SHA-256 and empty destination before import'
            & $Adapters.ImportGuest $Plan
            $stage = 'Inspect partial import and default registration before retrying'
            $created = & $Adapters.Inventory
            if ($created.Record -or ($inventory.DefaultId -and $inventory.DefaultId -ne $created.DefaultId)) {
                throw 'Registration changed'
            }
            $record = @{
                Distro = 'TSW-Ubuntu'; Id = $created.Target.Id; LinuxUser = 'tswoperator'
                Version = 1; Revision = $revision
                UbuntuSha256 = $Plan.Digest; Status = 'registered'
            }
            Assert-TswOwnedGuest $created $record
            & $Adapters.SaveGuest $record $false
        } else {
            Assert-TswOwnedGuest $inventory $record
            if ($record.Version -isnot [int] -and $record.Version -isnot [long]) { throw 'Invalid version' }
            if ($record.Version -ne 1 -or $record.Revision -cne $revision) { throw 'Provisioning revision changed' }
            if ($record.UbuntuSha256 -ne $Plan.Digest) { throw 'Image changed' }
            if ($record.Status -eq 'verified') {
                $record = @{
                    Distro = $record.Distro; Id = $record.Id; LinuxUser = $record.LinuxUser
                    Version = 1; Revision = $revision
                    UbuntuSha256 = $Plan.Digest; Status = 'registered'
                }
                & $Adapters.SaveGuest $record $true
            }
        }

        $stage = 'Verify Ubuntu 24.04, systemd, tswoperator password and sudo in an interactive console'
        $effective = & $Adapters.Guest
        $stage = 'Compare effective CPU, memory and ext4 space with -PlanResources after WSL restart'
        if ($effective.CpuThreads -ne $allocation.PlannedAllocation.CpuThreads -or
            $effective.MemoryBytes -lt $allocation.GuestCapacity.MemoryBytes -or
            $effective.MemoryBytes -gt $allocation.PlannedAllocation.MemoryBytes -or
            $effective.FreeDiskBytes -lt $allocation.Minimum.FreeDiskBytes) { throw 'Capacity mismatch' }

        $stage = 'Recheck registration and save the verified guest handoff'
        $final = & $Adapters.Inventory
        Assert-TswOwnedGuest $final $record
        if ($inventory.DefaultId -and $inventory.DefaultId -ne $final.DefaultId) { throw 'Default changed' }
        $handoff = @{
            Distro = $record.Distro; Id = $record.Id; LinuxUser = $record.LinuxUser
            Version = 1; Revision = $revision
            UbuntuSha256 = $Plan.Digest; Status = 'verified'; Ubuntu = '24.04'; WslVersion = 2
            EffectiveResources = $effective
        }
        & $Adapters.SaveGuest $handoff $true
        return @{ Code = 0; Report = $handoff }
    } catch {
        return @{ Code = 1; Message = "Blocked. $stage. No automatic removal or reset." }
    } finally { if ($lock) { $lock.Dispose() } }
}
