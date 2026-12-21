function Assert-TswSessionRegistration([object[]]$Entries, [string]$Distro) {
    # Lxss may include metadata keys alongside the distribution registrations.
    $guests = @($Entries | Where-Object {
        $_.PSObject.Properties['DistributionName'] -and $_.DistributionName -ceq $Distro
    })
    if ($guests.Count -ne 1 -or !$guests[0].PSObject.Properties['Version'] -or $guests[0].Version -ne 2) {
        throw 'Expected one registered WSL2 distribution for this owner'
    }
}
