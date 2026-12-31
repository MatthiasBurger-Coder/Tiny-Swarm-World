. "$PSScriptRoot/diagnostics.ps1"

# Labels describe requested commits only. Never echo arbitrary argument values.
function Get-TswUpdateLabel([string]$Revision, [string]$Source, [string]$Target) {
    $ordinal = [StringComparer]::Ordinal
    if ($ordinal.Equals($Revision, $Source)) { return 'release 0.4.0' }
    if ($ordinal.Equals($Revision, $Target)) { return 'release 0.5.0' }
    # Display only. The package and dependency lock are identical on these commits.
    $labels = [Collections.Generic.Dictionary[string,string]]::new($ordinal)
    $labels.Add('a0b89db716e96b088a1d7405df738a92c02384aa', 'RC-6.3 tag a0b89db7')
    $labels.Add('786b30f135a0504ba5ab13ef55bc3096c2506709', 'Beta-1 draft basis 786b30f1')
    $labels.Add('1780746861b9e09ed3abf4717ee63229a1819a15', 'Beta-1 development, WSL controller 17807468')
    $labels.Add('46071658a0773693b9205290183a2d02e144d55a', 'Beta-1 development, session helper 46071658')
    $labels.Add('9d1de0ae3213804aefcc7bb6321134643ddf5c6f', 'Beta-1 development, #574 merge 9d1de0ae')
    if ($labels.ContainsKey($Revision)) { return "package 0.6.3 ($($labels[$Revision]))" }
    return 'unknown revision'
}

# Release review may pin a subset of Linux WSL_SUCCESSORS here.
function Get-TswSuccessorPreviewPins {
    return @()
}

# Execution also requires an exact preview pin.
function Get-TswSuccessorExecutionPins {
    return @()
}

# Validate mode and consent before accessing the host.
function New-TswSetupPlan {
    param([hashtable]$Options)

    $modes = @('DryRun', 'PreviewLinux', 'PrepareLinux', 'Install', 'Preflight', 'PlanResources',
        'EnableFeatures', 'Provision', 'Diagnose', 'Resume', 'Update', 'Repair' |
        Where-Object { $Options[$_] })
    if (!$modes.Count -and !($Options.Values | Where-Object { [bool]$_ })) {
        return @{ Code = 0; Mode = 'Guided' }
    }
    if ($modes.Count -ne 1) {
        return @{ Code = 2; Message = 'Select exactly one setup mode.' }
    }
    $mode = $modes[0]
    if ($Options['SanitizedReport'] -and $mode -ne 'Diagnose') {
        return @{ Code = 2; Message = 'Use -SanitizedReport with -Diagnose.' }
    }
    if ($mode -ne 'Update' -and ($Options['SourceRevision'] -or $Options['TargetRevision'] -or
        $Options['InstallationRepository'] -or $Options['AdoptionManifest'] -or $Options['RecoverUpdate'] -or
        $Options['ApplyUpdate'] -or $Options['InfrastructureRoot'] -or $Options['ApproveRelayInspection'])) {
        return @{ Code = 2; Message = 'Update inputs require -Update.' }
    }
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
    if ($mode -eq 'Update') {
        $source = '346f4a43dbdc43380e7bc703ab185bc06746965b'
        $target = 'b3de7fa16e24c5702d61f855851c6c3255871489'
        $ordinal = [StringComparer]::Ordinal
        $historical = $ordinal.Equals($Options['SourceRevision'], $source) -and
            $ordinal.Equals($Options['TargetRevision'], $target)
        $preview = $false
        if ($ordinal.Equals($Options['SourceRevision'], '1780746861b9e09ed3abf4717ee63229a1819a15')) {
            $pins = @(Get-TswSuccessorPreviewPins | Where-Object {
                $_ -is [string] -and $_ -cmatch '^[0-9a-f]{40}\z' -and $ordinal.Equals($_, $Options['TargetRevision'])
            })
            $preview = $pins.Count -eq 1
        }
        if ($preview -and ($Options['ApplyUpdate'] -or $Options['RecoverUpdate'] -or $Options['AdoptionManifest'])) {
            $executionPins = @(Get-TswSuccessorExecutionPins | Where-Object {
                $_ -is [string] -and $ordinal.Equals($_, $Options['TargetRevision'])
            })
            if ($executionPins.Count -ne 1 -or $Options['AdoptionManifest']) {
                return @{ Code = 3; Message = 'Successor execution or adoption unsupported. Preserve the installation and journal.' }
            }
            if (!$Options['ApplyUpdate'] -or ($Options['ApplyUpdate'] -isnot [bool] -and
                $Options['ApplyUpdate'] -isnot [switch])) {
                return @{ Code = 2; Message = 'Successor execution requires -ApplyUpdate.' }
            }
        }
        if (!$historical -and !$preview) {
            $from = Get-TswUpdateLabel $Options['SourceRevision'] $source $target
            $to = Get-TswUpdateLabel $Options['TargetRevision'] $source $target
            return @{ Code = 3; Message = "Unsupported update. Requested $from -> $to. " +
                "Only prepared Git 0.4.0 ($source) -> 0.5.0 ($target) is supported. " +
                'Manifest not checked. No Windows or Linux changes. Preserve checkouts and journal. No downgrade.' }
        }
    }
    $path = '^/home/[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-][A-Za-z0-9_. -]*(?<! ))+\z'
    if ($Options.Distro -cnotmatch '^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\z' -or
        $Options.LinuxUser -cnotmatch '^[a-z_][a-z0-9_-]{0,31}\z' -or
        $Options.LinuxUser -ceq 'root' -or
        $Options.Repository -cnotmatch $path) {
        return @{ Code = 2; Message = 'Specify a distribution, non-root Linux user and absolute checkout under /home.' }
    }
    if ($mode -eq 'Update') {
        if ($Options['ApproveRelayInspection'] -isnot [bool] -or !$Options['ApproveRelayInspection'] -or
            $Options['InstallationRepository'] -cnotmatch $path -or
            $Options['InstallationRepository'] -ceq $Options.Repository -or
            ($Options['InfrastructureRoot'] -and ($Options['RecoverUpdate'] -or $Options['InfrastructureRoot'] -cnotmatch $path)) -or
            ($Options['AdoptionManifest'] -and ($Options['RecoverUpdate'] -or $Options['AdoptionManifest'] -cnotmatch $path))) {
            return @{ Code = 2; Message = 'Require -ApproveRelayInspection and a separate -InstallationRepository under /home. Omit adoption and infrastructure inputs for recovery.' }
        }
        return $Options + @{ Code = 0; Mode = $mode; SuccessorPreview = ($preview -and !$Options['ApplyUpdate'])
            SuccessorExecution = ($preview -and $Options['ApplyUpdate']) }
    }
    return @{
        Code = 0
        Mode = $mode
        SanitizedReport = [bool]$Options['SanitizedReport']
        Distro = $Options.Distro
        LinuxUser = $Options.LinuxUser
        Repository = $Options.Repository
    }
}

function Get-TswReviewedSuccessorPlan([hashtable]$Plan) {
    $options = $Plan.Clone()
    foreach ($field in 'Code','Mode','SuccessorPreview','SuccessorExecution','SessionCorrelation') {
        $options.Remove($field)
    }
    $review = New-TswSetupPlan $options
    if ($review.Code -ne 0 -or $review.Mode -cne 'Update' -or
        !($review.SuccessorPreview -or $review.SuccessorExecution) -or
        !$review.SuccessorPreview.Equals($Plan['SuccessorPreview']) -or
        !$review.SuccessorExecution.Equals($Plan['SuccessorExecution'])) {
        throw 'Expected a reviewed successor plan'
    }
    return $review
}

function Read-TswUpdateSnapshot($Plan, $Adapters) {
    $successor = $Plan['SuccessorPreview'] -or $Plan['SuccessorExecution'] -or
        $Plan['SourceRevision'] -ceq '1780746861b9e09ed3abf4717ee63229a1819a15'
    if ($successor) { $null = Get-TswReviewedSuccessorPlan $Plan }
    $snapshot = & $Adapters.UpdateSnapshot $Plan
    if ($successor) {
        if ($snapshot -isnot [hashtable] -or $snapshot.Snapshot -isnot [string] -or
            $snapshot.Snapshot -cnotmatch '^[A-F0-9]{64}\z' -or
            $snapshot.Correlation -isnot [string] -or $snapshot.Correlation -cnotmatch '^[a-f0-9]{64}\z' -or
            $snapshot.Services -isnot [string] -or $snapshot.Services -cnotmatch '^[a-f0-9]{64}\z') {
            throw 'Missing successor task identity'
        }
        return @{ Snapshot = $snapshot.Snapshot; Correlation = $snapshot.Correlation; Services = $snapshot.Services }
    }
    if ($snapshot -isnot [string] -or $snapshot -cnotmatch '^[A-F0-9]{64}\z') {
        throw 'Missing update identity'
    }
    return $snapshot
}

function Test-TswUpdateSnapshot($Before, $After) {
    $ordinal = [StringComparer]::Ordinal
    if ($Before -is [hashtable]) {
        return $ordinal.Equals($Before.Snapshot, $After.Snapshot) -and
            $ordinal.Equals($Before.Correlation, $After.Correlation) -and
            $ordinal.Equals($Before.Services, $After.Services)
    }
    return $ordinal.Equals($Before, $After)
}

function Invoke-TswUpdateHandoff($Plan, $Adapters, $Revision, $Snapshot) {
    if (!(Test-TswUpdateSnapshot $Snapshot (Read-TswUpdateSnapshot $Plan $Adapters))) {
        throw 'Session changed before update'
    }
    $guestPlan = $Plan.Clone()
    if ($Plan['SuccessorPreview'] -or $Plan['SuccessorExecution']) { $guestPlan.SessionCorrelation = $Snapshot.Correlation }
    $code = $null
    $stable = $false
    try {
        $code = & $Adapters.Linux $guestPlan $Revision
    } catch {
        $code = $null
    } finally {
        try {
            $stable = Test-TswUpdateSnapshot $Snapshot (Read-TswUpdateSnapshot $Plan $Adapters)
        } catch {
            $stable = $false
        }
    }
    if (!$stable -or $code -isnot [int]) {
        $status = if ($code -is [int]) { [string]$code } else { 'unknown' }
        if ($code -isnot [int] -or $code -eq 0) { $code = 1 }
        $detail = if ($Plan['SuccessorPreview']) { 'Check session ownership before using this preview.' }
            else { 'Check session ownership and the Linux journal. Linux may have committed. No automatic retry.' }
        return @{ Code = $code; Message = "Update unverified after handoff (guest exit $status). $detail" }
    }
    return @{ Code = $code; Message = "Update at $Revision exited with $code." }
}

function Invoke-TswSetupPlan {
    param([hashtable]$Plan, [hashtable]$Adapters)

    if ($Plan.Code -ne 0) { return $Plan }
    if ($Plan.Mode -eq 'Guided') { return Invoke-TswGuidedSetup $Adapters }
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
    if ($Plan.Mode -notin 'Diagnose', 'PreviewLinux', 'PrepareLinux', 'Install', 'Resume', 'Repair', 'Update') {
        return @{ Code = 2; Message = 'Invalid plan.' }
    }

    if ($Plan.Mode -eq 'Diagnose') { return Invoke-TswDiagnosis $Plan $Adapters }

    $stage = 'Windows checkout'
    try {
        $revision = & $Adapters.Revision
        if ($revision -isnot [string] -or $revision -cnotmatch '^[0-9a-f]{40}\z') {
            throw 'revision'
        }
        if ($Plan['Guided']) {
            $stage = 'guest validation'
            Assert-TswGuidedTarget $Plan $Adapters $revision
        }
        $checks = @('Running')
        if ($Plan.Mode -eq 'Update') {
            $stage = 'Update session'
            $snapshot = Read-TswUpdateSnapshot $Plan $Adapters
            $checks = @('Running', 'Verify')
        } elseif ($Plan.Mode -in 'Install', 'Resume', 'Repair') {
            $checks = @('Session', 'Running')
        }
        foreach ($stage in $checks) {
            if ($stage -eq 'Verify' -and $Plan['ApplyUpdate']) {
                & $Adapters.StartBridge $Plan $revision
            }
            $ok = & $Adapters[$stage] $Plan $revision
            if ($ok -isnot [bool] -or !$ok) { throw 'blocked' }
        }
        $stage = $Plan.Mode
        if ($stage -eq 'Update') {
            return Invoke-TswUpdateHandoff $Plan $Adapters $revision $snapshot
        }
        if ($stage -ne 'PreviewLinux') {
            return Invoke-TswHandoff $Plan $Adapters $revision
        }
        $code = & $Adapters.Linux $Plan $revision
        if ($code -isnot [int]) { throw 'Missing exit status' }
        return @{ Code = $code; Message = "$stage at $revision exited with $code." }
    } catch {
        if ($Plan['Guided']) { return @{ Code = 1; BlockedStage = $stage } }
        return @{ Code = 1; Message = "Blocked at $stage. No automatic repair." }
    }
}
