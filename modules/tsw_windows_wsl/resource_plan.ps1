function Get-TswResourceReport($Facts, $Baseline, [hashtable]$Limits) {
    $reserve = @{ CpuThreads = 2L; MemoryBytes = 4GB; FreeDiskBytes = 10GB }
    # Allow for kernel memory and the installed filesystem before Classic runs.
    $overhead = @{ CpuThreads = 0L; MemoryBytes = 1GB; FreeDiskBytes = 10GB }
    $current = @{
        CpuThreads = [long]($Facts.CpuThreads)
        MemoryBytes = [long]$Facts.MemoryBytes -shr 1
        VhdBytes = 1TB
        SwapBytes = [long][math]::Ceiling([double]$Facts.MemoryBytes / 4GB) * 1GB
    }
    foreach ($key in $Limits.Keys) { $current[$key] = $Limits[$key] }
    $changes = [ordered]@{}
    $guest = @{}
    $remaining = @{}
    $shortages = @{}
    $allocation = @{}
    foreach ($key in 'CpuThreads', 'MemoryBytes', 'FreeDiskBytes') {
        $available = [long]$Facts[$key] - $reserve[$key]
        $required = [long]$Baseline[$key] + $overhead[$key]
        if ($key -eq 'FreeDiskBytes') {
            # A new sparse VHD can grow only as far as the backing drive permits.
            $available -= $current.SwapBytes
            $allocation[$key] = [math]::Min([long]$current.VhdBytes, [math]::Max(0L, $available))
        } elseif ($Limits.ContainsKey($key)) {
            $allocation[$key] = $current[$key]
        } else {
            $target = [math]::Min([long]$Baseline.Recommended[$key] + $overhead[$key], $available)
            if ($key -eq 'MemoryBytes') { $target -= $target % 1GB }
            $allocation[$key] = [math]::Max($required, $target)
            if ($allocation[$key] -ne $current[$key]) {
                if ($key -eq 'MemoryBytes') { $changes.memory = "$($allocation[$key] / 1GB)GB" }
                else { $changes.processors = "$($allocation[$key])" }
            }
        }
        $guest[$key] = [math]::Max(0L, $allocation[$key] - $overhead[$key])
        $remaining[$key] = $available + $reserve[$key] - $allocation[$key]
        $gap = [math]::Max($required - $allocation[$key], [math]::Max($required, [long]$allocation[$key]) - $available)
        if ($gap -gt 0) { $shortages[$key] = $gap }
    }
    $preflight = Get-TswHostReport $Facts $Baseline
    $blocked = $shortages.Count -gt 0 -or $preflight.Status -eq 'blocker'
    return [ordered]@{
        Status = if ($blocked) { 'blocker' } else { 'feasible' }
        Preflight = $preflight
        Profile = 'service-access'
        Services = $Baseline.Services
        Minimum = @{
            CpuThreads = $Baseline.CpuThreads
            MemoryBytes = $Baseline.MemoryBytes
            FreeDiskBytes = $Baseline.FreeDiskBytes
        }
        Recommended = $Baseline.Recommended
        HostReservation = $reserve
        HostHeadroom = $remaining
        ConfiguredLimits = $current
        Overrides = $Limits
        PlannedAllocation = $allocation
        GuestOverhead = $overhead
        GuestCapacity = $guest
        Shortages = $shortages
        GlobalImpact = '.wslconfig affects all WSL2 distributions for this user after WSL restarts. No workloads will be stopped.'
        Changes = $changes
        Action = 'preview'
    }
}

function Assert-TswApprovedAllocation($Approval, $Report) {
    if ($Report.PlannedAllocation.CpuThreads -ne $Approval.CpuThreads -or
        $Report.PlannedAllocation.MemoryBytes -ne $Approval.MemoryBytes) {
        throw 'Allocation changed'
    }
}

function Invoke-TswResourcePlan($Plan, $Adapters) {
    $lock = $null
    $stage = 'Classic baseline'
    try {
        $approval = $Plan['Approval']
        if ($Plan.Approved -and $approval) {
            $stage = 'Wait for the other setup to finish and review the plan again'
            $lock = Open-TswSetupLock (& $Adapters.StateRoot)
        }
        $stage = 'Classic baseline'
        $baseline = & $Adapters.Baseline
        $stage = 'Windows inventory'
        $facts = & $Adapters.Facts
        $stage = 'Check .wslconfig encoding, sections and resource overrides'
        $snapshot = & $Adapters.ReadConfig
        $stage = 'Verify the WSL installation drive against the Windows profile drive'
        if (!(& $Adapters.ProfileDrive $snapshot.InstallPath)) {
            throw 'Unmeasured storage'
        }
        $stage = 'Calculate Classic resource capacity'
        $report = Get-TswResourceReport $facts $baseline $snapshot.Limits
        if ($report.Status -eq 'blocker') { return @{ Code = 1; Report = $report } }
        if ($Plan.Approved -and $approval) {
            $stage = 'Recheck the Windows checkout, TSW-Ubuntu ownership and approved allocation'
            Assert-TswGuidedApproval $approval (& $Adapters.Revision) (& $Adapters.Inventory)
            Assert-TswApprovedAllocation $approval $report
            if (!$report.Changes.Count) { throw 'Allocation already changed' }
        }
        if (!$report.Changes.Count) {
            $report.Action = 'unchanged'
        } elseif ($Plan.Approved) {
            if ($Plan['Expected'] -and ($report.Changes | ConvertTo-Json -Compress) -cne $Plan.Expected) {
                throw 'Allocation changed'
            }
            $stage = 'Global configuration update failed. Inspect .wslconfig and any backup before retrying'
            $report.Backup = & $Adapters.SaveConfig $snapshot $report.Changes
            $report.Action = 'saved, pending WSL restart'
        }
        return @{ Code = 0; Report = $report }
    } catch {
        return @{ Code = 1; Report = @{ Status = 'blocker'; Check = $stage } }
    } finally {
        if ($lock) { $lock.Dispose() }
    }
}
