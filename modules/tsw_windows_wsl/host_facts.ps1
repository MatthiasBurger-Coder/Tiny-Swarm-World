function Get-TswClassicBaseline {
    $digest = '47955C35D78C7CABE9A9BE776341FCEE1F74490A924D3699A83EBA5D080B9D22'
    if ((Get-FileHash -LiteralPath "$PSScriptRoot/classic.json").Hash -ne $digest) {
        throw 'Unreviewed Classic projection'
    }
    $limits = Get-Content -Raw -LiteralPath "$PSScriptRoot/classic.json" | ConvertFrom-Json -AsHashtable
    foreach ($item in $limits.Sources.GetEnumerator()) {
        if ((Get-FileHash -LiteralPath "$PSScriptRoot/../tsw_core/$($item.Key)").Hash -ne $item.Value) {
            throw 'Stale Classic baseline'
        }
    }
    return $limits
}

function Get-TswWslServices {
    Get-CimInstance Win32_Service -Filter "Name='WslService' OR Name='LxssManager'" -OperationTimeoutSec 10 -ErrorAction Stop |
        ForEach-Object Name
}

function Get-TswWslVersion {
    # Never invoke the installation stub on an unprovisioned host.
    $services = @(Get-TswWslServices)
    if (!$services.Count) { return }
    if ('WslService' -notin $services) { return 'unknown' }
    return Invoke-TswVersionProbe
}

function Invoke-TswVersionProbe {
    $start = [Diagnostics.ProcessStartInfo]::new("$env:SystemRoot/System32/wsl.exe", '--version')
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardInput = $start.RedirectStandardOutput = $start.RedirectStandardError = $true
    $process = [Diagnostics.Process]::Start($start)
    try {
        $process.StandardInput.Close()
        $output = $process.StandardOutput.ReadToEndAsync()
        $errors = $process.StandardError.ReadToEndAsync()
        if (!$process.WaitForExit(5000)) {
            $process.Kill()
            throw 'Version unavailable'
        }
        if ($process.ExitCode -or !$output.Wait(1000)) { throw 'Version unavailable' }
        $first = ($output.Result -replace '\x00', '' -split '\r?\n')[0]
        if ($first -match '\b\d+(?:\.\d+){2,3}\b') { return $Matches[0] }
        throw 'Unknown version'
    } finally { $process.Dispose() }
}

function Get-TswWindowsFacts {
    if (!$IsWindows) { throw 'Windows required' }
    $ErrorActionPreference = 'Stop'
    $system = Get-CimInstance Win32_ComputerSystem -OperationTimeoutSec 10
    $os = Get-CimInstance Win32_OperatingSystem -OperationTimeoutSec 10
    $cpu = @(Get-CimInstance Win32_Processor -OperationTimeoutSec 10)
    $identity = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
    $features = @{}
    foreach ($name in 'VirtualMachinePlatform', 'Microsoft-Windows-Subsystem-Linux') {
        $feature = Get-CimInstance Win32_OptionalFeature -Filter "Name='$name'" -OperationTimeoutSec 10
        $features[$name] = if ($feature -and $feature.InstallState -in 1,2) { $feature.InstallState -eq 1 }
    }
    $windows = 'HKLM:/SOFTWARE/Microsoft/Windows/CurrentVersion'
    $session = Get-ItemProperty -LiteralPath 'HKLM:/SYSTEM/CurrentControlSet/Control/Session Manager'
    $restart = (Test-Path "$windows/Component Based Servicing/RebootPending") -or
        (Test-Path "$windows/WindowsUpdate/Auto Update/RebootRequired") -or
        [bool]$session.PSObject.Properties['PendingFileRenameOperations']?.Value
    $ports = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
    $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($env:USERPROFILE))
    $version = try { Get-TswWslVersion } catch { 'unknown' }
    $inventory = @{
        Os = $os
        System = $system
        Cpu = $cpu
        Features = $features
        Version = $version
        Restart = $restart
        Administrator = $identity.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
        FreeDiskBytes = $drive.AvailableFreeSpace
        Ports = $ports
        Architecture = [Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
    }
    ConvertTo-TswHostFacts @inventory
}

function ConvertTo-TswHostFacts($Os, $System, $Cpu, $Features, $Version, $Restart,
                                $Administrator, $FreeDiskBytes, $Ports, $Architecture) {
    return @{
        OS = $os.Caption
        Build = [int]$os.BuildNumber
        Workstation = $os.ProductType -eq 1
        Architecture = $Architecture
        Virtualization = $system.HypervisorPresent -or ($cpu.Count -gt 0 -and
            !($cpu | Where-Object { !$_.VirtualizationFirmwareEnabled -or !$_.SecondLevelAddressTranslationExtensions }))
        Features = $features
        WslVersion = $version
        PendingRestart = $restart
        Administrator = $Administrator
        CpuThreads = $system.NumberOfLogicalProcessors
        MemoryBytes = $system.TotalPhysicalMemory
        FreeDiskBytes = $FreeDiskBytes
        OccupiedTcpPorts = @($ports | ForEach-Object Port | Sort-Object -Unique)
    }
}
