BeforeAll {
    . "$PSScriptRoot/../checkpoint.ps1"
    . "$PSScriptRoot/../setup_plan.ps1"
    . "$PSScriptRoot/../host_preflight.ps1"
    . "$PSScriptRoot/../host_facts.ps1"
    . "$PSScriptRoot/../resource_plan.ps1"
    . "$PSScriptRoot/../provision.ps1"
    . "$PSScriptRoot/../provision_adapters.ps1"
    . "$PSScriptRoot/../resource_config.ps1"
    . "$PSScriptRoot/../setup_adapters.ps1"
    . "$PSScriptRoot/../session_registration.ps1"
    $wrapper = "$PSScriptRoot/../../../setup_wsl.ps1"
}

Describe 'WSL adapter boundaries' {
    It 'keeps protected inventory separate from setup and node dispatch' {
        $target = @{ Distro = 'Selected'; LinuxUser = 'operator'; Repository = '/home/operator/helper' }
        $argv = Get-TswGuestArguments $target ('a' * 40) SessionInventory '1-245'
        $argv[15] | Should -BeExactly 'SessionInventory'
        $argv[16] | Should -BeExactly '1-245'
        $argv[9] | Should -Match 'modules.tsw_windows_wsl.session_inventory'
        $probe = Get-Content "$PSScriptRoot/../inventory_probe.ps1" -Raw
        $probe | Should -Match '-Action inventory '
        $probe | Should -Not -Match 'session_nodes|session_start|--user|Invoke-Expression'
    }

    It 'rejects duplicate, unknown and loosely typed provisioning fields' {
        $path = Join-Path $TestDrive 'guest.json'
        $record = @{
            Revision = 'a' * 40; Id = [guid]::NewGuid().ToString()
            UbuntuSha256 = 'b' * 64; Status = 'registered'
        }
        $verified = $record.Clone()
        $verified.Status = 'verified'
        $verified.EffectiveResources = @{ CpuThreads = 8; MemoryBytes = 16GB; FreeDiskBytes = 200GB }
        Write-TswCheckpoint $path (ConvertTo-TswGuestRecord $verified) $false
        (Read-TswGuestRecord $path).EffectiveResources.MemoryBytes | Should -Be 16GB
        $json = ConvertTo-TswGuestRecord $record
        Write-TswCheckpoint $path $json $true
        (Read-TswGuestRecord $path).Id | Should -Be $record.Id
        foreach ($bad in $json.Replace('"Version":1','"Version":1,"Version":1'),
                $json.Replace('"Version":1','"Version":"1"'), $json.Replace('{','{"extra":0,')) {
            Write-TswCheckpoint $path $bad $true
            { Read-TswGuestRecord $path } | Should -Throw
        }
    }

    It 'passes the Windows pin, capacity, bundle and digest as separate isolated guest arguments' {
        $target = @{ Distro = 'Selected'; LinuxUser = 'operator'; Repository = '/home/operator/tsw' }
        $arguments = Get-TswWorkspaceArguments $target ('a' * 40) (150GB) 'D:\Windows checkout\HEAD.bundle' ('b' * 64)
        $arguments.Count | Should -Be 19
        ($arguments[0..11] -join ' ') | Should -BeExactly '--distribution Selected --user operator --cd / --exec /usr/bin/python3 -I -S -B -'
        ($arguments[12..16] -join ' ') | Should -BeExactly "Selected operator /home/operator/tsw $('a' * 40) 161061273600"
        $arguments[17] | Should -BeExactly 'D:\Windows checkout\HEAD.bundle'
        $arguments[18] | Should -BeExactly ('b' * 64)
        { Get-TswWorkspaceArguments $target ('a' * 40) (150GB) 'HEAD.bundle' ('b' * 63) } |
            Should -Throw '*bundle digest*'
    }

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
        $stateRoot = Join-Path $TestDrive ([guid]::NewGuid().ToString())
        $fake = @{
            StateRoot = { $stateRoot }
            Registration = { "test-id" }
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
        $modes = 'DryRun', 'PreviewLinux', 'PrepareLinux', 'Install', 'Preflight', 'PlanResources',
            'EnableFeatures', 'Provision', 'Diagnose', 'Resume', 'Update', 'Repair'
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
        $LASTEXITCODE | Should -Be 2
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
        Test-TswVerificationEvent $json ('a' * 32) | Should -BeFalse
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
        foreach ($mode in 'Update') {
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
            $Arguments[9] | Should -Match '(?s)set -eu.*rev-parse --verify HEAD.*TSW_WSL_CHECK_ID.*modules\.tsw_windows_wsl --check'
            $Arguments[9] | Should -Match 'uid=\$\(/usr/bin/id -u\)\ntest "\$uid" -gt 0'
            $Arguments[9] | Should -Not -Match 'Test-Guest|/home/operator/tsw'
            $Arguments[15] | Should -BeExactly 'Check'
            return '{"check_id":"ID","operation":"verify","status":"SUCCESS","environment":"wsl2","reason":"bridge_verified"}'.Replace('ID', $Arguments[16])
        }
        Test-TswGuestCheckout $options ('a' * 40) | Should -BeTrue
        Should -Invoke Invoke-TswGuestProcess -Times 1 -Exactly
    }

    It 'passes a spaced checkout as data and binds the staged manifest' {
        $options.Repository = '/home/operator/Tiny Swarm World'
        $options.Install = $true
        $plan = New-TswSetupPlan $options
        $plan.Code | Should -Be 0
        $arguments = Get-TswGuestArguments $plan ('a' * 40) Install '-'
        $arguments[5] | Should -BeExactly $options.Repository
        $arguments[13] | Should -BeExactly $options.Repository
        $arguments[9] | Should -Not -Match 'Tiny Swarm World'
        $arguments[9] | Should -Match 'TSW_HOST_BINDINGS_PATH=.*wsl-host-binding/host-bindings.json'
    }

    It 'allows preparation before bridge creation and preserves Linux exit codes' {
        $fake.Linux = { param($target, $pin) $calls.Add($target.Mode); 17 }
        foreach ($mode in 'PreviewLinux', 'PrepareLinux', 'Install') {
            $calls.Clear()
            $request = $options.Clone()
            $request[$mode] = $true
            (Invoke-TswSetupPlan (New-TswSetupPlan $request) $fake).Code | Should -Be 17
            $prefix = if ($mode -eq 'Install') { 'Revision/Session/Running/Verify' } else { 'Revision/Running' }
            ($calls -join '/') | Should -BeExactly "$prefix/$mode"
        }
    }

    It 'reconciles an interrupted installation using the same handoff without replay' {
        $fake.Registration = { '00000000-0000-0000-0000-000000000001' }
        $fake.Linux = { throw 'interrupted after guest exit' }
        $options.Install = $true
        (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 1
        $path = Join-Path $stateRoot 'Test-Guest.install.json'
        [IO.File]::ReadAllText($path) | Should -Match 'started'
        $options.Install = $false
        $options.Resume = $true
        $fake.Linux = { param($target) $calls.Add($target.Mode); 0 }
        (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 0
        $calls[-1] | Should -Be 'Resume'
        $digest = (Get-FileHash -LiteralPath $path).Hash
        (Get-TswSessionTarget $path 'Test-Guest' $digest).Repository | Should -Be $options.Repository
        $fake.Registration = { 'other' }
        (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 1
        [IO.File]::WriteAllText($path, '{}')
        { Get-TswSessionTarget $path 'Test-Guest' $digest } | Should -Throw
        (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 1
        @($calls | Where-Object { $_ -eq 'Resume' }).Count | Should -Be 1
    }

    It 'retains the last durable phase across failed preparation and install handoffs' {
        foreach ($mode in 'PrepareLinux', 'Install') {
            $request = $options.Clone()
            $request[$mode] = $true
            $plan = New-TswSetupPlan $request
            $stage = if ($mode -eq 'Install') { 'install' } else { 'prepare' }
            $path = Join-Path $stateRoot "Test-Guest.$stage.json"
            $fake.Linux = { param($target) $calls.Add($target.Mode); 0 }
            $fake.Running = { $false }
            (Invoke-TswSetupPlan $plan $fake).Code | Should -Be 1
            Test-Path -LiteralPath $path | Should -BeFalse
            $fake.Running = { $true }
            $fake.Linux = { throw 'interrupted' }
            (Invoke-TswSetupPlan $plan $fake).Code | Should -Be 1
            (Get-Content -Raw $path | ConvertFrom-Json).Phase | Should -Be 'started'
            $fake.Linux = { 0 }
            (Invoke-TswSetupPlan $plan $fake).Code | Should -Be 0
            (Get-Content -Raw $path | ConvertFrom-Json).Phase | Should -Be 'returned'
            $fake.Linux = { param($target) $calls.Add($target.Mode); 0 }
            (Invoke-TswSetupPlan $plan $fake).Code | Should -Be 0
            $expected = if ($mode -eq 'Install') { 'Resume' } else { 'PrepareLinux' }
            $calls[-1] | Should -Be $expected
        }
    }

    It 'blocks concurrent handoffs and missing repair state before Linux execution' {
        $fake.Linux = { $calls.Add('unexpected'); 0 }
        $options.Repair = $true
        (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 1
        $options.Repair = $false
        $options.Install = $true
        $lock = Open-TswSetupLock $stateRoot
        try {
            (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 1
        } finally { $lock.Dispose() }
        $calls | Should -Not -Contain 'unexpected'
    }

    It 'never starts the installer on a failed verification' {
        $options.Install = $true
        $fake.Verify = { $false }
        $fake.Linux = { $calls.Add('Install'); 0 }
        (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 1
        $calls | Should -Not -Contain 'Install'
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
            StateRoot = { $TestDrive }
            Revision = { "a" * 40 }
            Baseline = { Get-TswClassicBaseline }
            Facts = { $calls.Add('inventory'); $sample }
            Session = { $calls.Add('session') }
            Running = { $calls.Add('guest') }
            Verify = { $calls.Add('verify') }
        }
    }

    Context 'Classic resource planning' {
        BeforeEach {
            $sample.CpuThreads = 10
            $sample.MemoryBytes = 21GB
            $sample.FreeDiskBytes = 176GB
            $configPath = Join-Path $TestDrive "$([guid]::NewGuid()).wslconfig"
            $inventory.ReadConfig = { Read-TswConfig $configPath }
            $inventory.ProfileDrive = { param($location) $null -eq $location }
            $inventory.SaveConfig = { param($snapshot, $changes)
                $calls.Add('save')
                Save-TswConfig $snapshot $changes
            }
            $resources = New-TswSetupPlan @{ PlanResources = $true }
        }

        Context 'Dedicated Ubuntu provisioning' {
            BeforeEach {
                [IO.File]::WriteAllText($configPath, "[wsl2]`nprocessors=8`nmemory=17GB")
                $provision = New-TswSetupPlan @{
                    Provision = $true; ApproveProvision = $true; UbuntuSha256 = 'a' * 64; UbuntuImage = 'ubuntu.tar'
                }
                $features = New-TswSetupPlan @{ EnableFeatures = $true; ApproveFeatures = $true }
                $state = @{ DefaultId = 'unrelated'; Target = $null; Record = $null; ExpectedPath = 'dedicated' }
                $inventory.Inventory = { $state.Clone() }
                $inventory.Enable = { param($name) $calls.Add($name); return $true }
                $inventory.ImportGuest = {
                    $calls.Add('import')
                    $state.Target = @{ Name = 'TSW-Ubuntu'; Version = 2; Id = 'owned'; Path = 'dedicated' }
                }
                $inventory.SaveGuest = { param($data) $state.Record = $data }
                $inventory.Guest = {
                    $calls.Add('operator')
                    @{ CpuThreads = 8; MemoryBytes = 16GB; FreeDiskBytes = 200GB }
                }
            }

            It 'scopes consent and refuses arbitrary target selection' {
                foreach ($invalid in @(
                    @{ Provision = $true; UbuntuSha256 = 'a' * 64 },
                    @{ EnableFeatures = $true },
                    @{ Preflight = $true; ApproveFeatures = $true },
                    @{ Provision = $true; ApproveProvision = $true; UbuntuSha256 = 'bad' },
                    @{ Provision = $true; ApproveProvision = $true; UbuntuSha256 = 'a' * 64; Distro = 'other' }
                )) { (New-TswSetupPlan $invalid).Code | Should -Be 2 }
            }

            It 'requests one missing feature per run and stops at pending restart' {
                $sample.Features.VirtualMachinePlatform = $false
                $sample.WslVersion = $null
                $requested = Invoke-TswSetupPlan $features $inventory
                $requested.Code | Should -Be 1
                $requested.Message | Should -Match 'Restart required'
                $sample.PendingRestart = $true
                $sample.Features.VirtualMachinePlatform = $true
                (Invoke-TswSetupPlan $features $inventory).Code | Should -Be 1
                (Invoke-TswSetupPlan $provision $inventory).Code | Should -Be 1
                $sample.PendingRestart = $false
                (Invoke-TswSetupPlan $features $inventory).Code | Should -Be 1
                ($calls -join '/') | Should -Be 'inventory/VirtualMachinePlatform/inventory/inventory/inventory/WSL'
            }

            It 'blocks pending global edits and shortages before import' {
                [IO.File]::WriteAllText($configPath, '')
                (Invoke-TswSetupPlan $provision $inventory).Code | Should -Be 1
                $sample.FreeDiskBytes = 100GB
                (Invoke-TswSetupPlan $provision $inventory).Code | Should -Be 1
                ($calls -join '/') | Should -Be 'inventory/inventory'
            }

            It 'resumes a failed guest check and repeats alongside an unrelated default' {
                $ready = $inventory.Guest
                $inventory.Guest = { throw 'sensitive detail' }
                $failed = Invoke-TswSetupPlan $provision $inventory
                $failed.Message | Should -Not -Match 'sensitive'
                $state.Record.Status | Should -Be 'registered'
                $inventory.Guest = $ready
                foreach ($run in 1,2) {
                    $result = Invoke-TswSetupPlan $provision $inventory
                    $result.Code | Should -Be 0
                    $result.Report.LinuxUser | Should -Be 'tswoperator'
                    $state.Record.EffectiveResources.MemoryBytes | Should -Be 16GB
                    $state.DefaultId | Should -Be 'unrelated'
                }
                ($calls -join '/') | Should -Be 'inventory/import/inventory/operator/inventory/operator'
            }

            It 'refuses a collision, including an uncheckpointed partial import' {
                $state.Target = @{ Name = 'tsw-ubuntu'; Version = 2; Id = 'foreign'; Path = 'other' }
                (Invoke-TswSetupPlan $provision $inventory).Code | Should -Be 1
                $state.Target.Name = 'TSW-Ubuntu'
                (Invoke-TswSetupPlan $provision $inventory).Code | Should -Be 1
                ($calls -join '/') | Should -Be 'inventory/inventory'
            }

            It 'rejects a mismatched archive before invoking WSL' {
                Mock Get-TswGuestRoot { $TestDrive }
                $provision.Image = Join-Path $TestDrive 'wrong.tar'
                [IO.File]::WriteAllText($provision.Image, 'wrong')
                { Import-TswUbuntu $provision } | Should -Throw '*Digest mismatch*'
            }

            It 'withdraws verified state when the operator check fails on repeat' {
                (Invoke-TswSetupPlan $provision $inventory).Code | Should -Be 0
                $inventory.Guest = { throw 'sudo unavailable' }
                (Invoke-TswSetupPlan $provision $inventory).Code | Should -Be 1
                $state.Record.Status | Should -Be 'registered'
                $state.Record.ContainsKey('EffectiveResources') | Should -BeFalse
            }

            It 'stops before guest access for a changed default or WSL1 import' {
                $inventory.ImportGuest = {
                    $state.Target = @{ Name = 'TSW-Ubuntu'; Version = 2; Id = 'owned'; Path = 'dedicated' }
                    $state.DefaultId = 'owned'
                }
                (Invoke-TswSetupPlan $provision $inventory).Code | Should -Be 1
                $state.Target = $null
                $inventory.ImportGuest = {
                    $state.Target = @{ Name = 'TSW-Ubuntu'; Version = 1; Id = 'owned'; Path = 'dedicated' }
                }
                (Invoke-TswSetupPlan $provision $inventory).Code | Should -Be 1
                $state.Record | Should -BeNullOrEmpty
                $calls | Should -Not -Contain 'operator'
            }

            It 'rejects insufficient measured resources and a replaced registration' {
                $inventory.Guest = { @{ CpuThreads = 8; MemoryBytes = 15GB; FreeDiskBytes = 200GB } }
                (Invoke-TswSetupPlan $provision $inventory).Code | Should -Be 1
                $state.Record.Status | Should -Be 'registered'
                $state.Target.Id = 'replacement'
                $inventory.Guest = { $calls.Add('unexpected') }
                (Invoke-TswSetupPlan $provision $inventory).Code | Should -Be 1
                ($calls -join '/') | Should -Be 'inventory/import/inventory'
            }
        }

        It 'previews the minimum and global impact without writing' {
            $result = Invoke-TswSetupPlan $resources $inventory
            $result.Code | Should -Be 0
            $report = $result.Report
            $report.GuestCapacity.CpuThreads | Should -Be 8
            $report.GuestCapacity.FreeDiskBytes | Should -Be 150GB
            $report.ConfiguredLimits.MemoryBytes | Should -Be (10GB + 512MB)
            $report.ConfiguredLimits.SwapBytes | Should -Be 6GB
            $report.Changes.memory | Should -Be '17GB'
            $report.GuestCapacity.MemoryBytes | Should -Be 16GB
            $report.HostHeadroom.MemoryBytes | Should -Be 4GB
            $report.GlobalImpact | Should -Match 'all WSL2 distributions'
            ($calls -join '/') | Should -Be 'inventory'
            Test-Path -LiteralPath $configPath | Should -BeFalse
        }

        It 'targets the Classic recommendation on ample hosts' {
            $sample.CpuThreads = 32
            $sample.MemoryBytes = 64GB
            $sample.FreeDiskBytes = 2TB
            $report = (Invoke-TswSetupPlan $resources $inventory).Report
            $report.GuestCapacity.CpuThreads | Should -Be 12
            $report.GuestCapacity.MemoryBytes | Should -Be 24GB
            $report.GuestCapacity.FreeDiskBytes | Should -Be (1TB - 10GB)
        }

        It 'blocks all shortages together without reducing the manifest' {
            $sample.CpuThreads--
            $sample.MemoryBytes -= 1GB
            $sample.FreeDiskBytes -= 2GB
            $resources.Approved = $true
            $result = Invoke-TswSetupPlan $resources $inventory
            $result.Code | Should -Be 1
            $result.Report.Shortages.CpuThreads | Should -Be 1
            $result.Report.Shortages.MemoryBytes | Should -Be 1GB
            $result.Report.Shortages.FreeDiskBytes | Should -Be 1GB
            $result.Report.Services | Should -Be (Get-TswClassicBaseline).Services
            $calls | Should -Not -Contain 'save'
        }

        It 'respects existing settings and reports VHD and host conflicts' {
            [IO.File]::WriteAllText($configPath, "[wsl2]`nmemory=16384MB`nprocessors=9`ndefaultVhdSize=149GB")
            $report = (Invoke-TswSetupPlan $resources $inventory).Report
            $report.Status | Should -Be 'blocker'
            $report.ConfiguredLimits.MemoryBytes | Should -Be 16GB
            $report.Shortages.MemoryBytes | Should -Be 1GB
            $report.Shortages.FreeDiskBytes | Should -Be 11GB
            $report.Shortages.CpuThreads | Should -Be 1
            $report.Changes.Count | Should -Be 0
        }

        It 'blocks a VHD that leaves no space for Ubuntu and honors disabled swap' {
            [IO.File]::WriteAllText($configPath, "[wsl2]`ndefaultVhdSize=150GB`nswap=0")
            $report = (Invoke-TswSetupPlan $resources $inventory).Report
            $report.Status | Should -Be 'blocker'
            $report.Shortages.FreeDiskBytes | Should -Be 10GB
            $report.ConfiguredLimits.SwapBytes | Should -Be 0
        }

        It 'blocks unmeasured installation storage before writing' {
            [IO.File]::WriteAllText($configPath, "[general]`ndistributionInstallPath=Z:\WSL")
            $resources.Approved = $true
            $result = Invoke-TswSetupPlan $resources $inventory
            $result.Code | Should -Be 1
            $result.Report.Check | Should -Match 'installation drive'
            $calls | Should -Not -Contain 'save'
        }

        It 'rejects duplicate or malformed settings and unrelated consent' {
            foreach ($setting in "memory=16GB`nMemory=17GB", 'memory=16GiB', 'processors=2GB', '[wsl2]') {
                { ConvertFrom-TswConfig "[wsl2]`n$setting" } | Should -Throw
            }
            (New-TswSetupPlan @{ Preflight = $true; ApproveGlobalConfig = $true }).Code | Should -Be 2
        }

        It 'honors readiness blockers even with consent' {
            $sample.PendingRestart = $true
            $resources.Approved = $true
            (Invoke-TswSetupPlan $resources $inventory).Code | Should -Be 1
            $calls | Should -Not -Contain 'save'
        }

        It 'backs up the original, preserves unrelated keys and repeats without a write' {
            $original = "# keep`n[wsl2]`nswap=0`n[experimental]`ndnsTunneling=true"
            [IO.File]::WriteAllText($configPath, $original)
            $approved = New-TswSetupPlan @{ PlanResources = $true; ApproveGlobalConfig = $true }
            $result = Invoke-TswSetupPlan $approved $inventory
            $result.Code | Should -Be 0
            [IO.File]::ReadAllText((Join-Path $TestDrive $result.Report.Backup)) | Should -BeExactly $original
            [IO.File]::ReadAllText($configPath) | Should -BeExactly $original.Replace("swap", "processors=8`nmemory=17GB`nswap")
            (Invoke-TswSetupPlan $approved $inventory).Report.Action | Should -Be 'unchanged'
            ($calls -join '/') | Should -Be 'inventory/save/inventory'
        }

        It 'refuses a stale snapshot even when only the UTF-8 BOM changed' {
            [IO.File]::WriteAllText($configPath, "$([char]0xfeff)[wsl2]")
            $snapshot = Read-TswConfig $configPath
            [IO.File]::WriteAllText($configPath, '[wsl2]')
            { Save-TswConfig $snapshot @{ memory = '16GB' } } | Should -Throw
            [IO.File]::ReadAllText($configPath) | Should -BeExactly '[wsl2]'
        }

        It 'restores previous content or absence after failed post-write verification' {
            Mock Confirm-TswConfig { throw 'injected' } -ParameterFilter {
                $Path -eq $configPath -and $Expected -match 'memory='
            }
            Mock Confirm-TswConfig {}
            $resources.Approved = $true
            (Invoke-TswSetupPlan $resources $inventory).Code | Should -Be 1
            Test-Path -LiteralPath $configPath | Should -BeFalse
            [IO.File]::WriteAllText($configPath, '# original')
            (Invoke-TswSetupPlan $resources $inventory).Code | Should -Be 1
            [IO.File]::ReadAllText($configPath) | Should -BeExactly '# original'
            Should -Invoke Confirm-TswConfig -Times 2 -Exactly -ParameterFilter {
                $Path -eq $configPath -and $Expected -match 'memory='
            }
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

Describe 'Opt-in session observations' {
    It 'requires both node and root observation consent and preserves plain keepalive' {
        foreach ($apply in $true, $false) {
            Assert-TswSessionConsent $apply $false $false
            { Assert-TswSessionConsent $apply $true $false } | Should -Throw '*ApproveRootObservations*'
            { Assert-TswSessionConsent $apply $false $true } | Should -Throw '*ApproveRootObservations*'
        }
        { Assert-TswSessionConsent $false $true $true } | Should -Throw
        Assert-TswSessionConsent $true $true $true
    }

    It 'keeps the session controller under the selected operator and requires explicit approval' {
        $target = @{ Distro = 'Selected'; LinuxUser = 'operator'; Repository = '/home/operator/tsw' }
        { Get-TswGuestArguments $target ('a' * 40) SessionNodes '-' } | Should -Throw '*approval*'
        $target.ApproveRootObservations = 'false'
        { Get-TswGuestArguments $target ('a' * 40) SessionNodes '-' } | Should -Throw '*approval*'
        $target.ApproveRootObservations = $true
        $result = Get-TswGuestArguments $target ('a' * 40) SessionNodes '-'
        $result[3] | Should -BeExactly 'operator'
        $result[15] | Should -BeExactly 'SessionNodes'
        $result[9] | Should -Match '--approve-session-start --approve-root-observations'
    }

    It 'reports historical checks only for the matching handoff and hides malformed content' {
        $path = Join-Path $TestDrive 'guest.session-result'
        $digest = 'F' * 64
        foreach ($status in 'preflight-unverified','nodes-unverified','nodes-verified') {
            Set-TswSessionResult $path $digest $status
            Get-TswSessionResult $path $digest | Should -Match "reported $status"
            Get-TswSessionResult $path ('E' * 64) | Should -Match 'unavailable'
        }
        [IO.File]::WriteAllText($path, 'untrusted')
        Get-TswSessionResult $path $digest | Should -Be 'Last session check unavailable.'
    }

    It 'requires explicit approval before entering a scheduled start' {
        { & "$PSScriptRoot/../session_start.ps1" -Distro Test-Guest -Digest ('F' * 64) } |
            Should -Throw '*approval required*'
    }
}

Describe 'Retained session link' {
    BeforeEach {
        $target = @{ Distro = 'Selected'; LinuxUser = 'operator'; Repository = '/home/operator/helper'
                     InstallationRepository = '/home/operator/old checkout' }
        $revision = 'a' * 40
        $id = [guid]::NewGuid().ToString()
        $proof = "1780746861b9e09ed3abf4717ee63229a1819a15 $('b' * 64)"
        Mock Get-TswSessionOwnerSid { 'owner' }
        $link = New-TswSessionLink $target $revision $id 'owner' $proof
    }

    It 'previews without installation state and binds approval to the complete handoff' {
        $preview = Save-TswSessionLink $TestDrive $link ''
        $preview.Enrolled | Should -BeFalse
        $path = Join-Path $TestDrive "Selected.session-$($preview.Digest).json"
        Test-Path $path | Should -BeFalse
        $other = New-TswSessionLink $target $revision ([guid]::NewGuid()) 'owner' $proof
        { Save-TswSessionLink $TestDrive $other $preview.Digest } | Should -Throw '*changed*'
        foreach ($attempt in 1,2) {
            (Save-TswSessionLink $TestDrive $link $preview.Digest).Enrolled | Should -BeTrue
        }
        Test-Path (Join-Path $TestDrive 'Selected.install.json') | Should -BeFalse
        $plan = Get-TswSessionTarget $path 'Selected' $preview.Digest -Linked
        $plan.Repository | Should -BeExactly $target.Repository
        $plan.ApproveRootObservations = $true
        { Get-TswGuestArguments $plan $revision SessionNodes '-' } | Should -Throw '*link evidence*'
        $argv = Get-TswGuestArguments $plan $revision LinkedSessionNodes '-'
        $argv[15] | Should -BeExactly 'LinkedSessionNodes'
        $argv[17] | Should -BeExactly $target.InstallationRepository
        $argv[18] | Should -BeExactly ('b' * 64)
        $plan.Remove('Correlation')
        { Get-TswGuestArguments $plan $revision LinkedSessionNodes '-' } | Should -Throw '*link evidence*'
        { Get-TswSessionTarget $path 'Selected' $preview.Digest } | Should -Throw
        Mock Get-TswSessionOwnerSid { 'different' }
        { Get-TswSessionTarget $path 'Selected' $preview.Digest -Linked } | Should -Throw
    }

    It 'requires a service pin and separate opt-in for the recovery action' {
        $serviceLink = New-TswSessionLink $target $revision $id 'owner' "$proof $('c' * 64)"
        $preview = Save-TswSessionLink $TestDrive $serviceLink ''
        $preview.ServiceRecoveryEligible | Should -BeTrue
        $preview.Digest | Should -Not -Be (Save-TswSessionLink $TestDrive $link '').Digest
        $null = Save-TswSessionLink $TestDrive $serviceLink $preview.Digest
        $path = Join-Path $TestDrive "Selected.session-$($preview.Digest).json"
        $plan = Get-TswSessionTarget $path 'Selected' $preview.Digest -Linked
        $plan.ApproveRootObservations = $true
        $plan.Logon = '1-42'
        { Get-TswGuestArguments $plan $revision RecoverServices '-' } | Should -Throw '*approval*'
        $plan.ApproveServiceRecovery = $true
        $argv = Get-TswGuestArguments $plan $revision RecoverServices '-'
        $argv[19] | Should -BeExactly ('c' * 64)
        $argv[20] | Should -BeExactly '1-42'
        $plan.Remove('Services')
        { Get-TswGuestArguments $plan $revision RecoverServices '-' } | Should -Throw
    }

    It 'isolates node and service results' {
        $path = Join-Path $TestDrive 'services'
        Set-TswSessionResult $path ('A' * 64) 'services-verified'
        Get-TswSessionResult $path ('A' * 64) -Services | Should -Match 'services-verified'
        Get-TswSessionResult $path ('A' * 64) | Should -Match 'unavailable'
    }

    It 'refuses a different controller, untrusted proof, or aliased checkout' {
        foreach ($bad in " $('b' * 64)", "$revision $('b' * 64)", "$proof extra") {
            { New-TswSessionLink $target $revision $id 'owner' $bad } | Should -Throw
        }
        $target.InstallationRepository = $target.Repository
        { New-TswSessionLink $target $revision $id 'owner' $proof } | Should -Throw
    }
}
