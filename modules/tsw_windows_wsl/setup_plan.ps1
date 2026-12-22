# Validate mode and consent before accessing the host.
function New-TswSetupPlan {
    param([hashtable]$Options)

    $modes = @('DryRun', 'PreviewLinux', 'PrepareLinux', 'Install', 'Preflight', 'PlanResources',
        'EnableFeatures', 'Provision', 'Diagnose', 'Resume', 'Update', 'Repair' |
        Where-Object { $Options[$_] })
    if ($modes.Count -ne 1) {
        return @{ Code = 2; Message = 'Select exactly one setup mode.' }
    }
    $mode = $modes[0]
    if (($Options['ApproveFeatures'] -and $mode -ne 'EnableFeatures') -or
        (($Options['ApproveProvision'] -or $Options['UbuntuImage'] -or $Options['UbuntuSha256']) -and $mode -ne 'Provision')) {
        return @{ Code = 2; Message = 'Approval and image inputs apply only to their corresponding mode.' }
    }
    if ($mode -eq 'PlanResources') {
        return @{ Code = 0; Mode = $mode; Approved = [bool]$Options['ApproveGlobalConfig'] }
    }
    if ($Options['ApproveGlobalConfig']) {
        return @{ Code = 2; Message = 'Global approval requires -PlanResources.' }
    }
    if ($mode -eq 'EnableFeatures') {
        if (!$Options['ApproveFeatures']) { return @{ Code = 2; Message = 'Review -Preflight before -ApproveFeatures.' } }
        return @{ Code = 0; Mode = $mode }
    }
    if ($mode -eq 'Provision') {
        if (!$Options['ApproveProvision'] -or $Options['Distro'] -or $Options['LinuxUser'] -or $Options['Repository'] -or
            $Options['UbuntuSha256'] -notmatch '^[0-9a-f]{64}\z') {
            return @{ Code = 2; Message = 'Review -PlanResources. Supply -ApproveProvision and -UbuntuSha256 for fixed TSW-Ubuntu/tswoperator.' }
        }
        return @{ Code = 0; Mode = $mode; Image = $Options['UbuntuImage']; Digest = $Options['UbuntuSha256'] }
    }
    if ($mode -eq 'Preflight') {
        return @{ Code = 0; Mode = $mode }
    }
    if ($mode -in 'Resume', 'Update', 'Repair') {
        $reason = @{
            Resume = 'Resume requires reconciliation with the Linux journal (#574).'
            Update = 'Update requires a supported revision pair (#575).'
            Repair = 'Repair requires a reviewed recovery plan (#574).'
        }
        return @{ Code = 3; Message = $reason[$mode] }
    }
    if ($Options.Distro -cnotmatch '^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\z' -or
        $Options.LinuxUser -cnotmatch '^[a-z_][a-z0-9_-]{0,31}\z' -or
        $Options.LinuxUser -ceq 'root' -or
        $Options.Repository -cnotmatch '^/home/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-][A-Za-z0-9_. -]*(?<! ))+\z') {
        return @{ Code = 2; Message = 'Specify a distribution, non-root Linux user and absolute checkout under /home.' }
    }
    return @{
        Code = 0
        Mode = $mode
        Distro = $Options.Distro
        LinuxUser = $Options.LinuxUser
        Repository = $Options.Repository
    }
}

function Invoke-TswSetupPlan {
    param([hashtable]$Plan, [hashtable]$Adapters)

    if ($Plan.Code -ne 0) { return $Plan }
    if ($Plan.Mode -in 'Provision', 'EnableFeatures') {
        return Invoke-TswProvision $Plan $Adapters
    }
    if ($Plan.Mode -eq 'PlanResources') {
        return Invoke-TswResourcePlan $Plan $Adapters
    }
    if ($Plan.Mode -eq 'Preflight') {
        $stage = 'Classic baseline'
        try {
            $baseline = & $Adapters.Baseline
            $stage = 'Windows inventory'
            $facts = & $Adapters.Facts
            $report = Get-TswHostReport $facts $baseline
            return @{ Code = [int]($report.Status -eq 'blocker'); Report = $report }
        } catch {
            $failure = New-TswFinding $stage $false 'Check the reviewed Classic sources and Windows CIM access, then repeat -Preflight.'
            return @{ Code = 1; Report = @{ Status = 'blocker'; Facts = $null; Checks = @($failure) } }
        }
    }
    if ($Plan.Mode -eq 'DryRun') {
        return @{ Code = 0; Message = "Preview for $($Plan.Distro): compare revisions, preview Linux preparation, prepare with approval, verify WSL2 and bridge, run preflight and installer preview, confirm installation. No changes." }
    }
    if ($Plan.Mode -notin 'Diagnose', 'PreviewLinux', 'PrepareLinux', 'Install') {
        return @{ Code = 2; Message = 'Invalid plan.' }
    }

    $stage = 'Windows checkout'
    try {
        $revision = & $Adapters.Revision
        if ($revision -isnot [string] -or $revision -cnotmatch '^[0-9a-f]{40}\z') {
            throw 'revision'
        }
        $checks = @('Running')
        if ($Plan.Mode -in 'Diagnose', 'Install') { $checks = @('Session', 'Running', 'Verify') }
        foreach ($stage in $checks) {
            $ok = & $Adapters[$stage] $Plan $revision
            if ($ok -isnot [bool] -or !$ok) { throw 'blocked' }
        }
        if ($Plan.Mode -eq 'Diagnose') {
            return @{ Code = 0; Message = "WSL2 host and bridge verified at $revision." }
        }
        $stage = $Plan.Mode
        $code = & $Adapters.Linux $Plan $revision
        if ($code -isnot [int]) { throw 'Missing exit status' }
        return @{ Code = $code; Message = "$stage at $revision exited with $code." }
    } catch {
        return @{ Code = 1; Message = "Blocked at $stage. No automatic repair." }
    }
}
