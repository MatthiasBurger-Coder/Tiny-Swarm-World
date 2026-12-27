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
    # Reviewed stdio management helper. Never execute scripts from the inspected path.
    $pins = @{
        'session_start.ps1' = 'A18A9AE6D04847D92CE4888E7ABCA8EE63EFBCFF4C9354B84333B3063FFF3281'
        'checkpoint.ps1' = '0B226001DCD4CB95FCFAED2C3DADF5DAE4F38D05B2531AA94CFA9D8644047B45'
        'session_registration.ps1' = 'A9D9B52E4A119D84CC97BB365FC4CEB322DBD25FAAFA37230449FE30419D3D96'
        'setup_plan.ps1' = '40714E989F50BA1FC038E6025496BC7FCCF65F3003A1F2F21A63EDF1388FBC40'
        'setup_adapters.ps1' = '3417870EB61DCC57DE063EFBF0D8490E28B914638C703B7FA1B88E778259BD65'
        'windows_session.ps1' = '516F8FC23BA30C8F56C8F408FBC1DBD0B8871E6314977874A3928A35AE42DD16'
        'diagnostics.ps1' = '54A059D5CA823CA44624C5FA474D5DA887F9F0F8D8B3AF28C7F7C14DACB294DE'
        'stdio.ps1' = '25D385F7CACE1EB892DBF6A361B3FC8B818DE527821750C26F3B1575153184B5'
        'wsl.config.json' = '6B3452238DEA214C890EE06BE59B9D8AFC33694177BC5AC07C6C5915D8D73F8D'
    }
    Assert-TswPhysicalSessionDirectory $Module
    foreach ($name in $pins.Keys) {
        $file = [IO.FileInfo]::new([IO.Path]::Combine($Module, $name))
        if (!$file.Exists -or $file.Length -gt 32768 -or $file.Attributes -band [IO.FileAttributes]::ReparsePoint -or
            !(Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256 -ErrorAction Stop).Hash.Equals($pins[$name])) {
            throw 'Unexpected recovery helper'
        }
    }
}

function Get-TswSuccessorLink([hashtable]$Plan, $Task, [object[]]$Entries, [string]$Distro) {
    $review = Get-TswReviewedSuccessorPlan $Plan
    if (!$Distro.Equals($review.Distro)) { throw 'Unexpected successor distribution' }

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
    $revision = Get-TswWindowsRevision
    if ($revision -cnotmatch '^[a-f0-9]{40}\z' -or
        (Get-TswWindowsRevision "$helper/../..") -cne $revision) {
        throw 'Session helper must match the reviewed management revision'
    }

    Assert-TswSessionRegistration $Entries $Distro
    $guest = $Entries | Where-Object { $_.PSObject.Properties['DistributionName'] -and $Distro.Equals($_.DistributionName) }
    $state = Join-Path $env:LOCALAPPDATA 'TinySwarmWorld/WSL'
    Assert-TswPhysicalSessionDirectory $state
    $link = Get-TswSessionTarget (Join-Path $state "$Distro.session-$digest.json") $Distro $digest -Linked
    if (!$link.Revision.Equals($revision) -or
        !$link.Registration.Equals(([guid]$guest.PSChildName).ToString('D')) -or
        !$link.Repository.Equals($review.Repository + '-session') -or
        !$link.LinuxUser.Equals($review.LinuxUser) -or !$link.InstallationRepository.Equals($review.InstallationRepository) -or
        !$link.ContainsKey('Services')) {
        throw 'Recovery link does not match the successor plan'
    }
    foreach ($path in $review.Repository, $review.InstallationRepository) {
        if (($path + '/').StartsWith($link.Repository + '/', [StringComparison]::Ordinal) -or
            ($link.Repository + '/').StartsWith($path + '/', [StringComparison]::Ordinal)) {
            throw 'Recovery and management checkouts overlap'
        }
    }
    return $link
}
