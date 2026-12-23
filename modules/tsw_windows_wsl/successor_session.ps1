# Read-only checks for the linked #574 recovery task from a separate management checkout.
function Assert-TswPhysicalSessionDirectory([string]$Path) {
    $directory = [IO.DirectoryInfo]::new($Path)
    if (!$directory.FullName.Equals($Path)) { throw 'Noncanonical session path' }
    while ($directory) {
        if (!$directory.Exists -or $directory.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'Unexpected session directory'
        }
        $directory = $directory.Parent
    }
}

function Assert-TswSuccessorHelper([string]$Module) {
    # Git blobs at 46071658a0773693b9205290183a2d02e144d55a. Never load code from this directory.
    $pins = @{
        session_start = 'E66B7ECC0981E9CD2F8D00C7C261C39B19458809A50AA584A37190B6C65DCD4A'
        checkpoint = 'B3EFCFE38F750C1E57718D6FE1FA8C35ED523A585F707BCE5980544D64902299'
        session_registration = 'D3F307695611C0E1291C545DE452A71BF1E6E76E20B721C6A573B2BBD5B66EAC'
        setup_plan = 'F7247E3EF76A705188368F943EF9A9804047EE6FB9266F11022CDD2B330535F6'
        setup_adapters = '93DF94C489C718EAE6DDB9D35889DF8E6F989696B7B33EEFE2FC774B4829B348'
        windows_session = '73263442A30D67E01913A34DC1E4ADA084D2BDB32DFA7B6B8ACBAC8E7CD33FA8'
    }
    Assert-TswPhysicalSessionDirectory $Module
    foreach ($name in $pins.Keys) {
        $file = [IO.FileInfo]::new([IO.Path]::Combine($Module, "$name.ps1"))
        if (!$file.Exists -or $file.Length -gt 16384 -or $file.Attributes -band [IO.FileAttributes]::ReparsePoint -or
            !(Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256 -ErrorAction Stop).Hash.Equals($pins[$name])) {
            throw 'Unexpected recovery helper'
        }
    }
}

function Get-TswSuccessorLink([hashtable]$Plan, $Task, [object[]]$Entries, [string]$Distro) {
    $options = $Plan.Clone()
    foreach ($field in 'Code','Mode','SuccessorPreview','Correlation','Services','RecoveryRepository') {
        $options.Remove($field)
    }
    $review = New-TswSetupPlan $options
    if ($review.Code -ne 0 -or $review.Mode -cne 'Update' -or $review['SuccessorPreview'] -isnot [bool] -or
        !$review.SuccessorPreview -or !$Distro.Equals($review.Distro)) { throw 'Expected initial successor preview' }

    $sid = Get-TswSessionOwnerSid
    $prefix = "Tiny Swarm World WSL session v1 $sid $Distro recovery-nodes "
    if (!$Task -or $Task.State -ne 'Running' -or @($Task.Actions).Count -ne 1 -or
        ![StringComparer]::Ordinal.Equals($Task.TaskName, "TinySwarmWorld-Session-$Distro") -or
        ![StringComparer]::OrdinalIgnoreCase.Equals($Task.Actions[0].Execute, (Join-Path $PSHOME 'pwsh.exe')) -or
        $Task.Description -cnotmatch ('^' + [regex]::Escape($prefix) + '([A-F0-9]{64})\z')) {
        throw 'Expected linked recovery task'
    }
    $digest = $Matches[1]
    $action = $Task.Actions[0]
    $suffix = "/session_start.ps1`" -Distro $Distro -Digest $digest -ApproveRootObservations -Linked -ApproveServiceRecovery"
    if ($action.Arguments -cnotmatch ('^-NoProfile -NonInteractive -File "([A-Z]:\\[^":/\r\n]+\\modules\\tsw_windows_wsl)' +
        [regex]::Escape($suffix) + '\z')) { throw 'Unexpected recovery action' }
    $helper = $Matches[1]
    if (!$helper.StartsWith("$env:USERPROFILE\", [StringComparison]::OrdinalIgnoreCase) -or
        $helper.Equals($PSScriptRoot, [StringComparison]::OrdinalIgnoreCase) -or $helper -match '[. ]\\') {
        throw 'Expected a separate recovery checkout in the owner profile'
    }
    Assert-TswSuccessorHelper $helper

    Assert-TswSessionRegistration $Entries $Distro
    $guest = $Entries | Where-Object { $_.PSObject.Properties['DistributionName'] -and $Distro.Equals($_.DistributionName) }
    $state = Join-Path $env:LOCALAPPDATA 'TinySwarmWorld/WSL'
    Assert-TswPhysicalSessionDirectory $state
    $link = Get-TswSessionTarget (Join-Path $state "$Distro.session-$digest.json") $Distro $digest -Linked
    if (!$link.Revision.Equals('46071658a0773693b9205290183a2d02e144d55a') -or
        !$link.Registration.Equals(([guid]$guest.PSChildName).ToString('D')) -or
        !$link.LinuxUser.Equals($review.LinuxUser) -or !$link.InstallationRepository.Equals($review.InstallationRepository) -or
        !$link.ContainsKey('Services')) {
        throw 'Recovery link does not match the preview'
    }
    foreach ($path in $review.Repository, $review.InstallationRepository) {
        if (($path + '/').StartsWith($link.Repository + '/', [StringComparison]::Ordinal) -or
            ($link.Repository + '/').StartsWith($path + '/', [StringComparison]::Ordinal)) {
            throw 'Recovery and preview checkouts overlap'
        }
    }
    return $link
}
