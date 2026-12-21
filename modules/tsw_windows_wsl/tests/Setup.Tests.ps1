BeforeAll {
    . "$PSScriptRoot/../setup_plan.ps1"
    . "$PSScriptRoot/../host_preflight.ps1"
    . "$PSScriptRoot/../host_facts.ps1"
    . "$PSScriptRoot/../setup_adapters.ps1"
    . "$PSScriptRoot/../session_registration.ps1"
    $wrapper = "$PSScriptRoot/../../../setup_wsl.ps1"
}

Describe 'WSL adapter boundaries' {
    It 'ignores registry metadata but requires one unambiguous WSL2 registration' {
        Set-StrictMode -Version Latest
        $metadata = [pscustomobject]@{ Metadata = 1 }
        $valid = [pscustomobject]@{ DistributionName = 'Selected'; Version = 2 }
        $other = [pscustomobject]@{ DistributionName = 'Other'; Version = 2 }
        $legacy = [pscustomobject]@{ DistributionName = 'Selected'; Version = 1 }
        $broken = [pscustomobject]@{ DistributionName = 'Selected' }
        Assert-TswSessionRegistration @($metadata, $valid, $other) Selected
        foreach ($entries in @(@($metadata, $other), @($valid, $valid), @($legacy), @($broken), @($legacy, $valid))) {
            { Assert-TswSessionRegistration $entries Selected } | Should -Throw '*one registered WSL2*'
        }
    }

    It 'accepts a single stderr line only on a successful exit with empty stdout' {
        $exe = (Get-Process -Id $PID).Path
        $flags = @('-NoProfile', '-NonInteractive', '-Command')
        $eventLine = '[Console]::Error.WriteLine("event")'
        Invoke-TswGuestProcess ($flags + $eventLine) $exe | Should -BeExactly 'event'
        foreach ($invalid in '[Console]::WriteLine("event")', "$eventLine; Write-Output 1",
                 "$eventLine; $eventLine", "$eventLine; exit 1", 'exit 0') {
            { Invoke-TswGuestProcess ($flags + $invalid) $exe } | Should -Throw 'Guest verification failed'
        }
    }

    It 'bounds the wait for a stalled client' {
        $exe = (Get-Process -Id $PID).Path
        { Invoke-TswGuestProcess @('-NoProfile', '-Command', 'Start-Sleep -Seconds 10') $exe 100 } |
            Should -Throw 'Guest verification timed out'
    }
}

Describe 'WSL setup contracts' {
    BeforeEach {
        $options = @{ Distro = 'Test-Guest'; LinuxUser = 'operator'; Repository = '/home/operator/tsw' }
        $calls = [System.Collections.Generic.List[string]]::new()
        $fake = @{
            Facts = { $calls.Add('Facts'); throw 'unexpected inventory' }
            Baseline = { $calls.Add('Baseline'); throw 'unexpected baseline' }
            Revision = { $calls.Add('Revision'); 'a' * 40 }
            Session = { $calls.Add('Session'); $true }
            Running = { $calls.Add('Running'); $true }
            Verify = { param($target, $pin)
                $calls.Add('Verify')
                return $target.Distro -ceq 'Test-Guest' -and $target.LinuxUser -ceq 'operator' -and
                    $target.Repository -ceq '/home/operator/tsw' -and $pin -ceq ('a' * 40)
            }
        }
    }

    It 'rejects missing and conflicting modes before inspection' {
        (New-TswSetupPlan $options).Code | Should -Be 2
        $modes = 'DryRun', 'Preflight', 'Diagnose', 'Resume', 'Update', 'Repair'
        foreach ($first in $modes) {
            foreach ($second in $modes) {
                if ($first -eq $second) { continue }
                $pair = $options.Clone()
                $pair[$first] = $pair[$second] = $true
                (Invoke-TswSetupPlan (New-TswSetupPlan $pair) $fake).Code | Should -Be 2
            }
        }
        $calls.Count | Should -Be 0
    }

    It 'previews without touching Windows, Git or Linux' {
        $options.DryRun = $true
        (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 0
        $calls.Count | Should -Be 0
    }

    It 'exposes the same exit contract through the root script' {
        $PSNativeCommandUseErrorActionPreference = $false
        $arguments = @('-Distro', 'Test-Guest', '-LinuxUser', 'operator', '-Repository', '/home/operator/tsw')
        & pwsh -NoProfile -File $wrapper @arguments -DryRun | Out-Null
        $LASTEXITCODE | Should -Be 0
        & pwsh -NoProfile -File $wrapper @arguments -Diagnose -Resume | Out-Null
        $LASTEXITCODE | Should -Be 2
        & pwsh -NoProfile -File $wrapper -Repair | Out-Null
        $LASTEXITCODE | Should -Be 3
    }

    It 'requires one successful WSL verification event with scalar fields' {
        $record = @{
            check_id = 'b' * 32
            operation = 'verify'
            status = 'SUCCESS'
            environment = 'wsl2'
            reason = 'bridge_verified'
        }
        $json = ConvertTo-Json $record -Compress
        Test-TswVerificationEvent $json | Should -BeTrue
        foreach ($invalid in 'garbage', "[$json]", "[$json,$json]", $json.Replace('wsl2', 'native_linux'),
                 $json.Replace('"status":', '"status":"BLOCKED","status":'),
                 $json.Replace('bridge_verified', 'bridge_unverified'), $json.Replace('SUCCESS', 'BLOCKED'),
                 $json.Replace('"verify"', '["verify"]')) {
            Test-TswVerificationEvent $invalid | Should -BeFalse -Because "invalid event must be rejected ($invalid)"
        }
    }

    It 'keeps live orchestration and credentials outside the wrapper' {
        foreach ($file in $wrapper, "$PSScriptRoot/../setup_plan.ps1", "$PSScriptRoot/../setup_adapters.ps1") {
            $source = Get-Content -Raw -LiteralPath $file
            $source | Should -Not -Match '--live|--approve-live|--recover|setup_linux\.sh|\b(docker|incus|sudo)\b'
            $source | Should -Not -Match 'Get-Credential|PSCredential|\.access\b|password|private.key|Copy-Item'
        }
    }

    It 'blocks operations without a supported lifecycle contract' {
        foreach ($mode in 'Resume', 'Repair', 'Update') {
            $request = $options.Clone()
            $request[$mode] = $true
            (Invoke-TswSetupPlan (New-TswSetupPlan $request) $fake).Code | Should -Be 3
        }
        $calls.Count | Should -Be 0
    }

    It 'rejects unsafe targets' {
        $options.Diagnose = $true
        foreach ($bad in @(@{Distro='--system'}, @{LinuxUser='root'}, @{Repository='/mnt/c/tsw'},
                           @{Repository='/home/operator/../tsw'}, @{Repository='/home/operator/x;id'})) {
            $request = $options.Clone()
            foreach ($key in $bad.Keys) { $request[$key] = $bad[$key] }
            (New-TswSetupPlan $request).Code | Should -Be 2
        }
    }

    It 'passes the same pin and explicit identity through ordered checks' {
        $options.Diagnose = $true
        (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 0
        ($calls -join '/') | Should -Be 'Revision/Session/Running/Verify'
    }

    It 'checks the pinned guest checkout and bridge in one invocation' {
        Mock Invoke-TswGuestProcess {
            ($Arguments[0..8] -join ' ') | Should -BeExactly '--distribution Test-Guest --user operator --cd /home/operator/tsw --exec /bin/sh -c'
            ($Arguments[10..14] -join ' ') | Should -BeExactly "tsw-check Test-Guest operator /home/operator/tsw $('a' * 40)"
            $Arguments[9] | Should -Match '(?s)set -eu.*rev-parse --verify HEAD.*find_spec.*modules\.tsw_windows_wsl --check'
            $Arguments[9] | Should -Match 'uid=\$\(/usr/bin/id -u\)\ntest "\$uid" -gt 0'
            $Arguments[9] | Should -Not -Match 'Test-Guest|/home/operator/tsw'
            return '{"check_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","operation":"verify","status":"SUCCESS","environment":"wsl2","reason":"bridge_verified"}'
        }
        Test-TswGuestCheckout $options ('a' * 40) | Should -BeTrue
        Should -Invoke Invoke-TswGuestProcess -Times 1 -Exactly
    }

    It 'stops at the first failed adapter and redacts errors' {
        $options.Diagnose = $true
        foreach ($name in 'Revision', 'Session', 'Running', 'Verify') {
            $calls.Clear()
            $broken = $fake.Clone()
            $broken[$name] = { $calls.Add('failure'); throw 'private detail' }
            $result = Invoke-TswSetupPlan (New-TswSetupPlan $options) $broken
            $result.Code | Should -Be 1
            $result.Message | Should -Not -Match 'private detail'
            $calls[-1] | Should -Be 'failure'
        }
    }

    It 'refuses a stopped guest or invalid pin without dispatch' {
        $options.Diagnose = $true
        foreach ($name in 'Running', 'Revision') {
            $broken = $fake.Clone()
            $broken[$name] = { $false }
            (Invoke-TswSetupPlan (New-TswSetupPlan $options) $broken).Code | Should -Be 1
        }
        $calls | Should -Not -Contain 'Verify'
    }
}

Describe 'Read-only Windows preflight' {
    BeforeEach {
        Set-StrictMode -Version Latest
        $sample = @{
            OS = 'Windows 11'; Workstation = $true; Build = 22631; Architecture = 'X64'
            Virtualization = $true; WslVersion = '2.5.1.0'; PendingRestart = $false
            Features = @{ VirtualMachinePlatform = $true; 'Microsoft-Windows-Subsystem-Linux' = $true }
            Administrator = $true; CpuThreads = 8; MemoryBytes = 16GB; FreeDiskBytes = 150GB
            OccupiedTcpPorts = @(1234)
        }
        $plan = New-TswSetupPlan @{ Preflight = $true }
        $calls = [System.Collections.Generic.List[string]]::new()
        $inventory = @{
            Baseline = { Get-TswClassicBaseline }
            Facts = { $calls.Add('inventory'); $sample }
            Session = { $calls.Add('session') }
            Running = { $calls.Add('guest') }
            Verify = { $calls.Add('verify') }
        }
    }

    It 'reports the Classic WSL floor without modifying the plan' {
        $result = Invoke-TswSetupPlan $plan $inventory
        $result.Code | Should -Be 0
        $result.Report.Status | Should -Be 'pass'
        $result.Report.Facts.MemoryBytes | Should -Be 16GB
        $result.Report.Checks.Count | Should -Be 12
        $plan.Count | Should -Be 2
    }

    It 'only suggests consent-bound setup for missing WSL and disabled features' {
        $sample.WslVersion = $null
        $sample.Features.VirtualMachinePlatform = $false
        $result = Invoke-TswSetupPlan $plan $inventory
        $result.Code | Should -Be 1
        $result.Report.Status | Should -Be 'blocker'
        $fixes = @($result.Report.Checks | Where-Object CanEnableWithConsent)
        $fixes.Count | Should -Be 2
        $fixes.Remediation | Should -Contain 'wsl.exe --install --no-distribution'
        ($calls -join '/') | Should -Be 'inventory'
    }

    It 'never launches the Windows installer stub without a WSL service' {
        Mock Get-TswWslServices { return }
        Mock Invoke-TswVersionProbe { throw 'unexpected launch' }
        Get-TswWslVersion | Should -BeNullOrEmpty
        Should -Invoke Get-TswWslServices -Times 1 -Exactly
        Should -Invoke Invoke-TswVersionProbe -Times 0 -Exactly
    }

    It 'rejects a stale projection before reading host facts' {
        Mock Get-FileHash { @{ Hash = 'changed' } }
        $result = Invoke-TswSetupPlan $plan $inventory
        $result.Code | Should -Be 1
        $result.Report.Checks[0].Check | Should -Be 'Classic baseline'
        $calls.Count | Should -Be 0
    }

    It 'maps firmware and CIM capacity and deduplicates TCP listeners' {
        $os = @{ Caption = 'Windows 11'; BuildNumber = '22631'; ProductType = 1 }
        $system = @{ HypervisorPresent = $false; NumberOfLogicalProcessors = 8; TotalPhysicalMemory = 16GB }
        $cpu = @(@{ VirtualizationFirmwareEnabled = $true; SecondLevelAddressTranslationExtensions = $true })
        $ports = @([pscustomobject]@{ Port = 443 }, [pscustomobject]@{ Port = 443 })
        $facts = ConvertTo-TswHostFacts $os $system $cpu $sample.Features '2.5.1.0' $false $true 150GB $ports 'X64'
        $facts.OccupiedTcpPorts.Count | Should -Be 1
        $facts.OccupiedTcpPorts[0] | Should -Be 443
        $facts.Virtualization | Should -BeTrue
        $facts.CpuThreads | Should -Be 8
        $facts.MemoryBytes | Should -Be 16GB
        $facts.FreeDiskBytes | Should -Be 150GB
    }

    It 'distinguishes an inaccessible service inventory from missing WSL' {
        Mock Get-TswWslServices { throw 'unavailable' }
        { Get-TswWslVersion } | Should -Throw
    }

    It 'allows modern WSL2 without the legacy optional component' {
        $sample.Features['Microsoft-Windows-Subsystem-Linux'] = $false
        $result = Invoke-TswSetupPlan $plan $inventory
        $result.Code | Should -Be 0
        $result.Report.Status | Should -Be 'warning'
    }

    It 'blocks <Field> independently' -ForEach @(
        @{ Field = 'Virtualization'; Value = $false }
        @{ Field = 'PendingRestart'; Value = $true }
        @{ Field = 'CpuThreads'; Value = 7 }
        @{ Field = 'MemoryBytes'; Value = 16GB - 1 }
        @{ Field = 'FreeDiskBytes'; Value = 150GB - 1 }
        @{ Field = 'Build'; Value = 19045 }
        @{ Field = 'Architecture'; Value = 'Arm64' }
        @{ Field = 'WslVersion'; Value = 'unknown' }
    ) {
        $sample[$Field] = $Value
        $result = Invoke-TswSetupPlan $plan $inventory
        $result.Code | Should -Be 1
        $blocked = @($result.Report.Checks | Where-Object Status -eq blocker)
        $blocked.Count | Should -Be 1
        $blocked[0].Remediation | Should -Not -BeNullOrEmpty
        $blocked[0].CanEnableWithConsent | Should -BeFalse
    }

    It 'warns about ingress ownership and elevation without changing either' {
        $sample.OccupiedTcpPorts = @(443, 1234)
        $sample.Administrator = $false
        $result = Invoke-TswSetupPlan $plan $inventory
        $result.Code | Should -Be 0
        $result.Report.Status | Should -Be 'warning'
        @($result.Report.Checks | Where-Object Status -eq warning).Count | Should -Be 2
    }

    It 'blocks and redacts failed inventory' {
        $inventory.Facts = { throw 'private detail' }
        $result = Invoke-TswSetupPlan $plan $inventory
        $result.Code | Should -Be 1
        ($result.Report | ConvertTo-Json -Depth 6) | Should -Not -Match 'private detail'
    }
}
