function New-TswFinding($Check, [bool]$Passed, $Action, [switch]$Warning, [switch]$Enable) {
    $status = if ($Passed) { 'pass' } elseif ($Warning) { 'warning' } else { 'blocker' }
    return [ordered]@{
        Check = $Check
        Status = $status
        Remediation = if (!$Passed) { $Action }
        CanEnableWithConsent = !$Passed -and $Enable.IsPresent
    }
}

function Get-TswHostReport([hashtable]$Facts, $Baseline) {
    $busy = @($Baseline.IngressPorts | Where-Object { $_ -in $Facts.OccupiedTcpPorts })
    $checks = @(
        New-TswFinding Windows ($Facts.Workstation -and $Facts.Build -ge 22000) 'Use Windows 11. Check with winver.exe.'
        New-TswFinding Architecture ($Facts.Architecture -eq 'X64') 'Use an x64 host for the x86_64 guest.'
        New-TswFinding Virtualization ($Facts.Virtualization -eq $true) 'Check systeminfo.exe and enable virtualization in firmware.'
        foreach ($name in 'VirtualMachinePlatform', 'Microsoft-Windows-Subsystem-Linux') {
            $enabled = $Facts.Features[$name]
            if ($name -eq 'Microsoft-Windows-Subsystem-Linux') {
                New-TswFinding $name ($enabled -eq $true) "Optional for WSL2. Inspect with Get-WindowsOptionalFeature -Online -FeatureName $name" -Warning
            } elseif ($null -eq $enabled) {
                New-TswFinding $name $false "Inspect with Get-WindowsOptionalFeature -Online -FeatureName $name"
            } else {
                New-TswFinding $name $enabled "Enable-WindowsOptionalFeature -Online -FeatureName $name -NoRestart" -Enable
            }
        }
        if ($Facts.WslVersion -eq 'unknown') {
            New-TswFinding WSL $false 'Check wsl.exe --version and review wsl.exe --update.'
        } else {
            New-TswFinding WSL ([bool]$Facts.WslVersion) 'wsl.exe --install --no-distribution' -Enable
        }
        New-TswFinding Restart ($Facts.PendingRestart -eq $false) 'Save work, then run Restart-Computer and repeat preflight.'
        New-TswFinding Administrator ($Facts.Administrator -eq $true) 'For approved changes only, use Start-Process pwsh -Verb RunAs.' -Warning
        New-TswFinding CpuThreads ($Facts.CpuThreads -ge $Baseline.CpuThreads) "Provide at least $($Baseline.CpuThreads) logical CPUs. Inspect Get-CimInstance Win32_Processor."
        New-TswFinding MemoryBytes ($Facts.MemoryBytes -ge $Baseline.MemoryBytes) "Provide at least $($Baseline.MemoryBytes / 1GB) GiB RAM. Inspect Get-CimInstance Win32_ComputerSystem."
        New-TswFinding FreeDiskBytes ($Facts.FreeDiskBytes -ge $Baseline.FreeDiskBytes) "Free at least $($Baseline.FreeDiskBytes / 1GB) GiB on the profile drive. Inspect Get-Volume."
        New-TswFinding Ingress ($busy.Count -eq 0) "Check bridge ownership with Get-NetTCPConnection -State Listen -LocalPort $($busy -join ',')" -Warning
    )
    $status = if ('blocker' -in $checks.Status) { 'blocker' } elseif ('warning' -in $checks.Status) { 'warning' } else { 'pass' }
    return [ordered]@{ Status = $status; Facts = $Facts; Checks = $checks }
}
