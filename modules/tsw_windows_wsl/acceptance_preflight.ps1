function Get-TswAcceptanceProduct([hashtable]$Config, [string]$Root) {
    if ($Config.candidate_directory -isnot [string] -or
        $Config.candidate_directory -cnotmatch '^[A-Za-z0-9_-]+\z' -or
        (Get-TswWindowsRevision $Root) -cne $Config.management) {
        throw 'Invalid controller checkout'
    }
    $product = Join-Path (Split-Path $Root) $Config.candidate_directory
    if ($product -eq $Root -or (Get-Item -LiteralPath $product -Force).Attributes -band [IO.FileAttributes]::ReparsePoint -or
        (Get-TswWindowsRevision $product) -cne $Config.candidate) { throw 'Invalid product checkout' }
    return $product
}

function Get-TswManagementRoot([string]$Revision) {
    if ($Revision -cnotmatch '^[a-f0-9]{40}\z') { throw 'Invalid management revision' }
    $candidate = (Get-Item -LiteralPath "$PSScriptRoot/../..").FullName
    $management = Join-Path (Split-Path $candidate) "tsw-management-$Revision"
    if ($management -eq $candidate) { throw 'Expected separate management checkout' }
    $directory = [IO.DirectoryInfo]::new($management)
    while ($directory) {
        if (!$directory.Exists -or $directory.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'Invalid management checkout'
        }
        $directory = $directory.Parent
    }
    if ((Get-TswWindowsRevision $management) -cne $Revision) { throw 'Management checkout mismatch' }
    foreach ($relative in 'setup_wsl.ps1','modules','modules/tsw_windows_wsl') {
        if ((Get-Item -LiteralPath "$management/$relative" -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'Unexpected management link'
        }
    }
    if (@(Get-ChildItem -LiteralPath "$management/modules/tsw_windows_wsl" -Force -Recurse -Attributes ReparsePoint).Count) {
        throw 'Unexpected management link'
    }
    return $management
}

# Read release policy only from the independently reviewed management checkout.
function Get-TswAcceptanceManagement([hashtable]$Config) {
    $candidate = Get-TswWindowsRevision
    if ($Config.management -isnot [string] -or $Config.management -ceq $candidate -or
        $Config.management -ceq $Config.source -or $Config.candidate -cne $candidate) {
        throw 'Management or candidate mismatch'
    }
    $management = Get-TswManagementRoot $Config.management
    . "$management/modules/tsw_windows_wsl/setup_plan.ps1"
    Assert-TswAcceptanceUpgrade $Config $candidate
    return $management
}

function Get-TswAcceptanceSessionProof($Management, $Options) {
    # Resolve both the release policy and the session inspector in the same checkout.
    . "$Management/modules/tsw_windows_wsl/setup_plan.ps1"
    . "$Management/modules/tsw_windows_wsl/setup_adapters.ps1"
    $review = New-TswSetupPlan $Options
    if ($review.Code -ne 0 -or !($review.SuccessorPreview -or $review.SuccessorExecution) -or
        !(Test-TswRunningGuest $review)) { throw 'Upgrade session unavailable' }
    return Read-TswUpdateSnapshot $review (New-TswSetupAdapters)
}

function Assert-TswAcceptanceSession($Management, $Options, $Evidence, [bool]$Bind, $Creation) {
    $proof = Get-TswAcceptanceSessionProof $Management $Options
    if (![StringComparer]::Ordinal.Equals($proof.Correlation, $Creation)) { throw 'Wrong creation journal' }
    $fields = @($Options.InstallationRepository, $proof.Snapshot, $proof.Correlation, $proof.Services)
    $bytes = [Text.Encoding]::UTF8.GetBytes(($fields -join '|'))
    $digest = [Security.Cryptography.SHA256]::HashData($bytes)
    if ($Bind) {
        $file = [IO.File]::Open($Evidence, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
        try { $file.Write($digest, 0, $digest.Length) } finally { $file.Dispose() }
    }
    $item = Get-Item -LiteralPath $Evidence -Force -ErrorAction Stop
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint -or $item.Length -ne 32 -or
        [Convert]::ToHexString([IO.File]::ReadAllBytes($Evidence)) -cne [Convert]::ToHexString($digest)) {
        throw 'Upgrade session changed'
    }
}

function Assert-TswSourceContext($Plan, $Approval, $Config, $Mode) {
    if (Get-ScheduledTask -TaskPath '\' -ErrorAction Stop | Where-Object TaskName -eq 'TSW-WSL13-HostReservation') {
        throw 'Host reserved'
    }
    . "$PSScriptRoot/provision.ps1"
    . "$PSScriptRoot/provision_adapters.ps1"
    $inventory = Get-TswGuestInventory
    Assert-TswOwnedGuest $inventory $inventory.Record
    if ($inventory.Record.Status -cne 'verified' -or $inventory.Record.Revision -cne $Config.candidate) {
        throw 'Wrong provisioning receipt'
    }
    $guard = 'import sys; from modules.tsw_windows_wsl.scenario_upgrade import inspect_source; inspect_source(*sys.argv[1:])'
    & python.exe -B -c $guard $Plan $Approval $Mode context *> $null
    if ($LASTEXITCODE) { throw 'Source context unavailable' }
}

function Confirm-TswSourceFixture($Plan, $Approval, $Config, $Management, $Mode) {
    $options = @{
        Distro='TSW-Ubuntu'; LinuxUser=$Config.user; Repository=$Config.management_repository
        InstallationRepository=$Config.upgrades[$Config.track].installation
        SourceRevision=$Config.source; TargetRevision=$Config.candidate
        Update=$true; ApproveRelayInspection=$true; ApplyUpdate=$false; RecoverUpdate=$false
    }
    Assert-TswSourceContext $Plan $Approval $Config $Mode
    $before = Get-TswAcceptanceSessionProof $Management $options
    $probe = 'import sys; from modules.tsw_windows_wsl.scenario_upgrade import inspect_source; inspect_source(*sys.argv[1:])'
    $raw = & python.exe -B -c $probe $Plan $Approval $Mode observe 2>$null
    if ($LASTEXITCODE) { throw 'Source identity unavailable' }
    $fixture = $raw | ConvertFrom-Json -AsHashtable
    if ($fixture.creation -cne $before.Correlation -or $fixture.guest -cne $Config.fixture.guest) {
        throw 'Unexpected source identity'
    }
    if ((Get-TswAcceptanceManagement $Config) -cne $Management) { throw 'Management checkout changed' }
    $after = Get-TswAcceptanceSessionProof $Management $options
    foreach ($key in 'Snapshot','Correlation','Services') {
        if ($before[$key] -cne $after[$key]) { throw 'Source session changed' }
    }
    Assert-TswSourceContext $Plan $Approval $Config $Mode
    if ($Mode -ceq 'draft') {
        $directory = New-TswBundleDirectory
        $file = [IO.File]::Open((Join-Path $directory.FullName 'fixture.json'), 'CreateNew', 'Write', 'None')
        try { $file.Write([Text.Encoding]::UTF8.GetBytes(($fixture | ConvertTo-Json -Compress))) }
        finally { $file.Dispose() }
        return $directory.Name
    }
}

function Assert-TswAcceptanceUpgrade([hashtable]$Config, [string]$Revision) {
    $ordinal = [StringComparer]::Ordinal
    if (!$ordinal.Equals($Config.candidate, $Revision) -or !$ordinal.Equals($Config.user, 'tswoperator')) {
        throw 'Acceptance checkout or operator mismatch'
    }
    $roots = @()
    foreach ($name in 'upgrade','recover_upgrade') {
        $spec = $Config.upgrades[$name]
        $path = $spec.installation
        $plan = New-TswSetupPlan @{
            Update = $true; Distro = 'TSW-Ubuntu'; LinuxUser = $Config.user
            Repository = $Config.management_repository; InstallationRepository = $path
            SourceRevision = $Config.source; TargetRevision = $Revision
            ApplyUpdate = $true; RecoverUpdate = ($name -ceq 'recover_upgrade')
            ApproveRelayInspection = $true
        }
        if ($plan.Code -ne 0 -or !$plan.SuccessorExecution) {
            throw [NotSupportedException]::new('Acceptance requires an executable WSL successor for both upgrades')
        }
        if (!$ordinal.Equals($spec.active, "$path/.tiny-swarm-world/product/active/code") -or
            !$ordinal.Equals($spec.journal, "$path/.tiny-swarm-world/installation/product-upgrade.json")) {
            throw 'Upgrade evidence must belong to the selected installation'
        }
        $roots += $path
    }
    $seen = @()
    foreach ($path in @($Config.repository, $Config.management_repository) + $roots) {
        if ($path -isnot [string] -or $path -cnotmatch '^/home/tswoperator(?:/[-a-zA-Z0-9_][-a-zA-Z0-9_.]*)+\z') {
            throw 'Invalid acceptance checkout'
        }
        $prefix = "$path/"
        foreach ($other in $seen) {
            if ($prefix.StartsWith($other, [StringComparison]::Ordinal) -or
                $other.StartsWith($prefix, [StringComparison]::Ordinal)) {
                throw 'Acceptance checkouts must not overlap'
            }
        }
        $seen += $prefix
    }
}
function Test-TswAcceptanceLogin($Config) {
    if (!$Config.ContainsKey('portainer_auth')) { return $true }
    if ($Config.portainer_auth -cne 'internal-test') { return $false }
    if ($Config.track -ceq 'platform') { return $true }
    return ($Config.track -cin 'upgrade','recover_upgrade' -and
        $Config['candidate_directory'] -is [string] -and $Config.candidate_directory -cmatch '^[A-Za-z0-9_-]+\z' -and
        $Config['disposable_guest'] -is [bool] -and $Config.disposable_guest -and
        $Config['remove_disposable_guest'] -is [bool] -and !$Config.remove_disposable_guest)
}
