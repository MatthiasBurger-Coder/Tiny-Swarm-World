# The guided route locks workspace staging separately from the Linux handoffs.
function Invoke-TswGuidedSetup($Adapters) {
    $again = 'Run .\setup_wsl.ps1 again.'
    $declined = @{ Code = 130; Message = 'Plan declined. No changes.' }
    $stage = 'Review the clean Windows checkout and run .\setup_wsl.ps1 -Preflight.'
    try {
        $revision = & $Adapters.Revision
        if ($revision -isnot [string] -or $revision -cnotmatch '^[a-f0-9]{40}\z') { throw 'Unknown revision' }
        $report = Get-TswHostReport (& $Adapters.Facts) (& $Adapters.Baseline)
        $missing = @($report.Checks | Where-Object Status -eq blocker)
        $summary = "Classic on TSW-Ubuntu (WSL2), user tswoperator. Revision $revision. Check Windows, plan resources, prepare Ubuntu and review deployment."
        if ($report.Facts.PendingRestart) {
            return @{ Code = 1; Message = "$summary Save work and restart Windows. $again" }
        }
        $stage = 'Check TSW-Ubuntu registration and guest.json ownership. Preserve existing distributions.'
        # Canonical noble/SHA256SUMS, pinned independently of the downloaded archive.
        $digest = 'bb415d824822c4b878125729af451a5d18fb13d1cf5cbed9a7393ad64ac6039e'
        $uri = 'https://releases.ubuntu.com/noble/ubuntu-24.04.5-wsl-amd64.wsl'
        $inventory = & $Adapters.Inventory
        $approval = @{
            Revision = $revision; Digest = $digest
            Id = if ($inventory.Record) { $inventory.Record.Id }
            Status = if ($inventory.Record) { $inventory.Record.Status }
        }
        Assert-TswGuidedApproval $approval $revision $inventory
        $verified = $inventory.Record -and $inventory.Record.Status -ceq 'verified'
        if ($verified) { $missing = @($missing | Where-Object Check -ne FreeDiskBytes) }
        $blocked = @($missing | Where-Object { !$_.CanEnableWithConsent })
        if ($blocked.Count) { return @{ Code = 1; Message = "$summary $($blocked[0].Remediation)" } }
        if ($missing.Count) {
            $name = $missing[0].Check
            if (!$report.Facts.Administrator) {
                return @{ Code = 1; Message = "$summary Open elevated PowerShell under the same account to review $name. $again" }
            }
            if (!(& $Adapters.Confirm "$summary Enable $name system-wide? This affects all WSL users. Windows may need a restart.")) { return $declined }
            $result = Invoke-TswProvision @{ Mode = 'EnableFeatures'; Approval = $approval } ($Adapters + @{ ApprovedFeature = $name })
            if ($result.ContainsKey('Message') -and $result.Message.StartsWith('Requested ')) {
                $result.Message = $result.Message.Replace('Repeat -Preflight.', "Return to ordinary PowerShell. $again")
            }
            return $result
        }
        if ($report.Facts.Administrator) {
            return @{ Code = 1; Message = "$summary Return to ordinary PowerShell. $again" }
        }
        if ($verified) {
            if (!(& $Adapters.Confirm "$summary Continue the verified guest and check existing progress?")) { return $declined }
            return Invoke-TswGuidedHandoff $Adapters $approval
        }
        $resources = Invoke-TswResourcePlan @{ Approved = $false } $Adapters
        if ($resources.Code) { return $resources }
        $plan = $resources.Report
        $approval.CpuThreads = $plan.PlannedAllocation.CpuThreads
        $approval.MemoryBytes = $plan.PlannedAllocation.MemoryBytes
        $summary += " $($plan.PlannedAllocation.CpuThreads) CPUs, $($plan.PlannedAllocation.MemoryBytes / 1GB) GiB RAM."
        if ($plan.Changes.Count) {
            $changes = ConvertTo-Json $plan.Changes -Compress
            if (!(& $Adapters.Confirm "$summary $($plan.GlobalImpact) Apply ${changes}?")) { return $declined }
            $result = Invoke-TswResourcePlan @{ Approved = $true; Expected = $changes; Approval = $approval } $Adapters
            if ($result.Code) { return $result }
            return @{ Code = 1; Message = "Save work and restart WSL to apply the allocation. $again" }
        }
        $action = if ($inventory.Record) { 'Recheck the dedicated guest' } else { "Download and import $uri" }
        if (!(& $Adapters.Confirm "$summary $action, stage this revision and prepare loopback access?")) { return $declined }
        $file = $null
        try {
            if (!$inventory.Record) {
                Assert-TswGuidedApproval $approval (& $Adapters.Revision) (& $Adapters.Inventory)
                $stage = 'Check Canonical download access and temporary disk space.'
                $file = [IO.Path]::GetTempFileName()
                & $Adapters.Download $uri $file
            }
            $stage = 'Recheck the Windows checkout before provisioning.'
            if ((& $Adapters.Revision) -cne $revision) { throw 'Revision changed' }
            $result = Invoke-TswProvision @{ Mode = 'Provision'; Image = $file; Digest = $digest; Approval = $approval } $Adapters
            if ($result.Code) { return $result }
        } finally {
            if ($file) { [IO.File]::Delete($file) }
        }
        $stage = 'Check the dedicated guest and its matching Windows checkout.'
        if ($approval.Id -and $approval.Id -cne $result.Report.Id) { throw 'Registration changed' }
        $approval.Id = $result.Report.Id
        $approval.Status = $result.Report.Status
        return Invoke-TswGuidedHandoff $Adapters $approval
    } catch {
        return @{ Code = 1; Message = "Blocked. $stage" }
    }
}

function Assert-TswGuidedTarget($Plan, $Adapters, $Revision) {
    Assert-TswGuidedApproval $Plan.Approval $Revision (& $Adapters.Inventory)
    if ($Plan.Approval.Status -cne 'verified' -or
        (& $Adapters.Registration $Plan) -cne $Plan.Registration) { throw 'Registration changed' }
}

function Invoke-TswGuidedHandoff($Adapters, $Approval) {
    $revision = $Approval.Revision
    $target = @{
        Distro = 'TSW-Ubuntu'; LinuxUser = 'tswoperator'
        Repository = '/home/tswoperator/Tiny-Swarm-World'
        Guided = $true; Mode = 'Bind'; Code = 0; Approval = $Approval
    }
    $stage = 'Wait for any other setup to finish and retry with the original checkout.'
    $lock = $null
    try {
        $lock = Open-TswSetupLock (& $Adapters.StateRoot)
        $stage = 'Verify TSW-Ubuntu ownership and the original checkout.'
        $id = ([guid]$Approval.Id).ToString('D')
        $target.Registration = $id
        Assert-TswGuidedTarget $target $Adapters (& $Adapters.Revision)
        $busy = @(& $Adapters.BusyPorts)
        if ($busy.Count -and (& $Adapters.Bridge $target $Revision $id).Status -cne 'mapped') {
            return @{ Code = 1; Message = "Blocked. Check listener ownership with Get-NetTCPConnection -State Listen -LocalPort $($busy -join ',')" }
        }
        $stage = 'Compare TSW-Ubuntu checkpoints with the original checkout before continuing.'
        $prepare = Get-TswCheckpointStatus $target $Adapters $Revision $id prepare
        $install = Get-TswCheckpointStatus $target $Adapters $Revision $id install
        if ('stale' -in ($prepare,$install) -or ($install -ne 'absent' -and $prepare -ne 'returned')) {
            throw 'Inconsistent checkpoints'
        }
        if ($prepare -ne 'returned') {
            $stage = 'Check Windows Node.js interop, Git and Python in TSW-Ubuntu.'
            $toolsCode = & $Adapters.GuestTools $target
            if ($toolsCode -eq 130) { return @{ Code = 130; Message = 'Guest package installation declined.' } }
            if ($toolsCode -isnot [int] -or $toolsCode) { throw 'Guest tools unavailable' }
            $stage = 'Verify TSW-Ubuntu ownership and the original checkout.'
            Assert-TswGuidedTarget $target $Adapters (& $Adapters.Revision)
            $stage = "Check Git, ext4 space and ownership of $($target.Repository) in TSW-Ubuntu."
            if ($prepare -eq 'absent') { & $Adapters.Stage $target $Revision | Out-Null }
            $stage = 'Verify TSW-Ubuntu ownership and the original checkout.'
            Assert-TswGuidedTarget $target $Adapters (& $Adapters.Revision)
            $stage = 'Verify the guest checkout, private wsl-host-binding directory and Linux Node.js.'
            $bind = & $Adapters.Linux $target $Revision
            if ($bind -eq 130) { return @{ Code = 130; Message = 'Guest setup interrupted.' } }
            if ($bind -isnot [int] -or $bind) { throw 'Binding failed' }
        } elseif (!(& $Adapters.Running $target)) {
            $stage = 'Start TSW-Ubuntu as tswoperator and repeat .\setup_wsl.ps1.'
            if ((& $Adapters.Wake $target) -ne 0) { throw 'Guest unavailable' }
        }
    } catch {
        return @{ Code = 1; Message = "Blocked. $stage" }
    } finally { if ($lock) { $lock.Dispose() } }

    $stage = 'Verify TSW-Ubuntu ownership and the original checkout.'
    try {
        $modes = if ($prepare -eq 'returned') { 'Install' } else { 'PreviewLinux','PrepareLinux','Install' }
        foreach ($mode in $modes) {
            $target.Mode = $mode
            $result = Invoke-TswSetupPlan $target $Adapters
            if ($result.Code) {
                if ($result['BlockedStage']) {
                    return @{ Code = 1; Message = "Blocked at $($result.BlockedStage). Check TSW-Ubuntu ownership and the approved checkout before retrying .\setup_wsl.ps1." }
                }
                if ($result.Code -eq 3 -and $mode -in 'PreviewLinux','PrepareLinux') {
                    return @{ Code = 3; Message = 'Preparation paused. Start a fresh WSL session by running .\setup_wsl.ps1 again in PowerShell from the same checkout.' }
                }
                $detail = if ($result.Code -eq 130) { 'Interrupted.' } else { "Blocked during $mode (exit $($result.Code))." }
                return @{ Code = $result.Code; Message = "$detail Review the reported prerequisite and rerun .\setup_wsl.ps1 with the same checkout." }
            }
        }
        return Get-TswGuidedCompletion $target $Adapters
    } catch {
        return @{ Code = 1; Message = "Blocked. $stage" }
    }
}

function Get-TswGuidedCompletion($Target, $Adapters) {
    $diagnose = ".\setup_wsl.ps1 -Diagnose -Distro $($Target.Distro) -LinuxUser $($Target.LinuxUser) -Repository $($Target.Repository)"
    $lines = [Collections.Generic.List[string]]::new()
    $committed = $false
    $code = 1
    try {
        $guided = $Target['Guided'] -or $Target.ContainsKey('Approval')
        if ($guided) { Assert-TswGuidedTarget $Target $Adapters (& $Adapters.Revision) }
        $report = (Invoke-TswDiagnosis @{ Distro = $Target.Distro; LinuxUser = $Target.LinuxUser
            Repository = $Target.Repository; SanitizedReport = $true } $Adapters).Report
        if ($guided) {
            Assert-TswGuidedTarget $Target $Adapters (& $Adapters.Revision)
            if ($report.Revision -isnot [string] -or $report.Revision -cne $Target.Approval.Revision -or
                $report.Windows.prepare -isnot [string] -or $report.Windows.prepare -cne 'returned' -or
                $report.Windows.install -isnot [string] -or $report.Windows.install -cne 'returned') {
                throw 'Unverified guided checkpoints'
            }
        }
        $committed = $report.Linux.Recovery -is [string] -and $report.Linux.Recovery -ceq 'committed'
        if ($committed -and $report.AccessStatus -ceq 'probed') {
            $services = 'portainer','nexus','infisical','service-access','traefik'
            $ready = 0
            foreach ($service in $services) {
                $reason = $report.Access[$service]
                if ($reason -is [string] -and $reason -ceq 'ready') {
                    $lines.Add("Reachable: https://$service.tsw.local/")
                    $ready++
                } else {
                    if ($reason -isnot [string] -or $reason -cnotin 'dns','certificate','tls','network','warmup','http') {
                        $reason = 'unverified'
                    }
                    $lines.Add("Access incomplete for ${service}: $reason.")
                }
            }
            if ($ready -eq $services.Count) { $code = 0 }
        }
    } catch { $code = 1 }
    if ($committed) {
        $lines.Insert(0, "Installation committed in $($Target.Distro).")
    } else {
        $lines.Insert(0, 'Installation status unverified. Preserve the recovery journal.')
    }
    $lines.Add("Protected guest configuration: $($Target.Repository)/.tiny-swarm-world/local/live-installation.env")
    if ($code) { $lines.Add("Access verification incomplete. Run $diagnose") }
    return @{ Code = $code; Message = $lines -join [Environment]::NewLine }
}
