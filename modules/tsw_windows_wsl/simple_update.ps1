# Windows owns target resolution and consent for relay observations. Linux owns the update.
function Read-TswSimpleUpdate([string[]]$Command) {
    if (!$Command -or $Command[0] -cne 'update') { throw 'Expected update' }
    $flags = @{}
    $service = $null
    $target = $null
    for ($i = 1; $i -lt $Command.Count; $i++) {
        $word = $Command[$i]
        if ($i -eq 1 -and $word -cmatch '^[a-z][a-z0-9_-]{0,62}\z') {
            $service = $word
            continue
        }
        if ($word -cnotin '--check','--json','--all','--to','--preview','--live','--approve-live',
            '--recover','--approve-relay-inspection' -or $flags[$word]) { throw 'Invalid option' }
        $flags[$word] = $true
        if ($word -ceq '--to') {
            $i++
            if ($i -ge $Command.Count -or $Command[$i] -cnotmatch '^[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}\z') {
                throw 'Expected release identifier'
            }
            $target = $Command[$i]
        }
    }
    $check = $flags['--check']
    $live = [bool]$flags['--live']
    $component = $service -or $flags['--all']
    $inspect = !$check -and (!$component -or $live)
    if (($check -and ($Command[1] -cne '--check' -or ($flags.Keys | Where-Object { $_ -cnotin '--check','--json' }))) -or
        ($flags['--all'] -and ($service -or $target)) -or ($live -and $flags['--preview']) -or
        (!$live -and $flags['--approve-live']) -or (!$inspect -and $flags['--approve-relay-inspection'])) {
        throw 'Conflicting options'
    }
    return @{
        Product = !$check -and !$component; Target = $target; Live = $live; Recover = [bool]$flags['--recover']
        Inspect = $inspect; Approved = [bool]$flags['--approve-relay-inspection']
        Arguments = @($Command | Where-Object { $_ -cne '--approve-relay-inspection' })
    }
}

function Get-TswSimpleTarget($Adapters) {
    $revision = & $Adapters.Revision
    $inventory = & $Adapters.Inventory
    $record = $inventory.Record
    Assert-TswOwnedGuest $inventory $record
    if ($record.Status -cne 'verified' -or $revision -cnotmatch '^[a-f0-9]{40}\z') { throw 'Missing owner' }
    $state = & $Adapters.StateRoot
    Assert-TswPhysicalSessionDirectory $state
    $path = Join-Path $state "$($record.Distro).install.json"
    $item = Get-Item -LiteralPath $path -Force
    if ($item.Length -gt 8192 -or $item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unsafe receipt' }
    $digest = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
    $receipt = Get-TswSessionTarget $path $record.Distro $digest
    if ($receipt.Registration -cne ([guid]$record.Id).ToString('D') -or
        $receipt.Registration -cne (& $Adapters.Registration $receipt) -or
        $receipt.LinuxUser -cne $record.LinuxUser -or $receipt.Revision -cne $record.Revision -or
        !$receipt.Repository.StartsWith("/home/$($record.LinuxUser)/", [StringComparison]::Ordinal)) {
        throw 'Wrong installation'
    }
    if (!(& $Adapters.Running $receipt)) { throw 'Stopped' }
    $management = if ($revision -ceq $receipt.Revision) { $receipt.Repository }
                  else { "/home/$($receipt.LinuxUser)/tsw-management-$revision" }
    return @{
        Distro = $receipt.Distro; LinuxUser = $receipt.LinuxUser; Registration = $receipt.Registration
        Revision = $revision; Repository = $management; InstallationRepository = $receipt.Repository
        SourceRevision = $receipt.Revision; Receipt = $digest
    }
}

function New-TswSimpleProductPlan($Target, $Request) {
    $policy = Read-TswReleasePolicy
    if ($Target.SourceRevision -ceq $policy.Historical.source_revision) {
        if ($Request.Target -and $Request.Target -cne $policy.Historical.target_release) { throw 'Wrong target' }
        $pin = $policy.Historical.target_revision
    } else {
        $pins = @($policy.Preview | Where-Object { !$Request.Target -or $policy.Tags[$_] -ceq $Request.Target })
        if ($pins.Count -ne 1) { throw 'Ambiguous or unsupported release' }
        $pin = $pins[0]
    }
    $plan = New-TswSetupPlan ($Target + @{
        Update = $true; TargetRevision = $pin; ApplyUpdate = $Request.Live; RecoverUpdate = $Request.Recover
        ApproveRelayInspection = $Request.Approved; AdoptionManifest = $null; InfrastructureRoot = $null
    })
    if ($plan.Code) { throw 'Unsupported release' }
    return $plan
}

function Invoke-TswSimpleUpdate([string[]]$Command, $Adapters) {
    $result = @{ Code = 2; Message = 'Invalid update arguments. Use tsw update --check [--json].'; Dispatched = $false }
    try { $request = Read-TswSimpleUpdate $Command } catch { return $result }
    $result.Code = 1
    try {
        $result.Message = 'Cannot verify the running registered WSL2 installation. Check the owner, checkout and guest status.'
        $target = Get-TswSimpleTarget $Adapters
        if ($request.Inspect -and !$request.Approved) {
            $result.Message = 'Relay inspection requires separate approval. Use --approve-relay-inspection.'
            if ([Console]::IsInputRedirected) { return $result }
            [Console]::Error.WriteLine('Inspect relay ownership and read root-owned node unit hashes? Type yes to approve.')
            if ([Console]::ReadLine() -cne 'yes') { return $result }
            $request.Approved = $true
        }
        $result.Message = 'WSL2 target changed. Preserve the installation and journal.'
        $snapshot = $null
        if ($request.Product) {
            $result.Message = 'No unique approved Windows transition. Check --to, release grants and the separate management checkout.'
            $plan = New-TswSimpleProductPlan $target $request
            $result.Message = 'WSL2 update blocked. Verify the session, management checkout and bridge.'
            $snapshot = Read-TswUpdateSnapshot $plan $Adapters
            if ($plan.SuccessorPreview -or $plan.SuccessorExecution) { $plan.SessionCorrelation = $snapshot.Correlation }
        } else {
            $plan = $target.Clone()
            if ($request.Inspect) {
                # Component updates require the registered session, independent of product succession.
                $snapshot = & $Adapters.UpdateSnapshot $plan
                if ($snapshot -isnot [string] -or $snapshot -cnotmatch '^[A-F0-9]{64}\z') { throw 'Missing session' }
            }
        }
        if ($snapshot -and !(& $Adapters.Verify $plan $target.Revision)) { throw 'Unverified bridge' }
        $fresh = Get-TswSimpleTarget $Adapters
        if ($fresh.Receipt -cne $target.Receipt -or $fresh.Revision -cne $target.Revision -or
            ($snapshot -and !(Test-TswUpdateSnapshot $snapshot (& $Adapters.UpdateSnapshot $plan)))) {
            throw 'Changed session'
        }
        $guest = $plan.Clone()
        $guest.Mode = 'SimpleUpdate'
        $guest.SimpleArguments = $request.Arguments
        $guest.ApproveRelayInspection = $request.Approved
        $result.Message = 'Update unverified. Inspect the installation and journal before retrying.'
        $result.Dispatched = $true
        $code = & $Adapters.Linux $guest $target.Revision
        $after = Get-TswSimpleTarget $Adapters
        if ($code -isnot [int] -or $after.Receipt -cne $target.Receipt -or $after.Revision -cne $target.Revision -or
            ($snapshot -and !(Test-TswUpdateSnapshot $snapshot (& $Adapters.UpdateSnapshot $plan)))) {
            throw 'Unverified result'
        }
        $result.Code = $code
        $result.Message = $null
    } catch { return $result }
    return $result
}
