BeforeAll {
    . "$PSScriptRoot/../checkpoint.ps1"
    . "$PSScriptRoot/../setup_plan.ps1"
    . "$PSScriptRoot/../guided.ps1"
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
    It 'allows a cold bridge to become verified after the original fifteen polls' {
        $child = [pscustomobject]@{ ElapsedMilliseconds=0; HasExited=$false }
        $child | Add-Member ScriptMethod WaitForExit { param($ms) $this.ElapsedMilliseconds += $ms; return $false }
        Mock Test-TswStdioBridge { $child.ElapsedMilliseconds -ge 14000 }
        Wait-TswStdioBridge $child 'TSW-Ubuntu' ('a' * 40) 'registration' $child
        $child.ElapsedMilliseconds | Should -Be 14000
        Should -Invoke Test-TswStdioBridge -Exactly -Times 28
    }

    It 'rejects a late proof and stops immediately on bridge exit' {
        $child = [pscustomobject]@{ ElapsedMilliseconds=59400; HasExited=$false; ExitCode=2 }
        $child | Add-Member ScriptMethod WaitForExit { param($ms) $this.ElapsedMilliseconds += $ms; return $this.HasExited }
        Mock Test-TswStdioBridge { $child.ElapsedMilliseconds += 200; return $true }
        { Wait-TswStdioBridge $child 'TSW-Ubuntu' 'rev' 'registration' $child } | Should -Throw '*60 seconds*'
        $child.ElapsedMilliseconds = 0
        $child.HasExited = $true
        { Wait-TswStdioBridge $child 'TSW-Ubuntu' 'rev' 'registration' $child } | Should -Throw '*exited (2)*'
        Should -Invoke Test-TswStdioBridge -Exactly -Times 1
    }

    It 'forwards only configured non-secret inputs into the WSL child' {
        $config = Get-Content -Raw "$PSScriptRoot/../wsl.config.json" | ConvertFrom-Json -AsHashtable
        $start = [Diagnostics.ProcessStartInfo]::new()
        $start.Environment.Clear()
        $start.Environment['WSLENV'] = 'PRIVATE'
        $start.Environment['TSW_SETUP_MAX_CONCURRENCY'] = '2'
        $config.environment.TSW_SETUP_MAX_CONCURRENCY = '4'
        $config.environment.TSW_DEPLOYMENT_VERIFY_TIMEOUT_SECONDS = '350'
        Set-TswGuestEnvironment $start $config
        $start.Environment['TSW_SETUP_MAX_CONCURRENCY'] | Should -Be '2'
        $start.Environment['TSW_DEPLOYMENT_VERIFY_TIMEOUT_SECONDS'] | Should -Be '350'
        $keys = $start.Environment['WSLENV'].Split(':')
        $keys.Count | Should -Be 2
        $keys | Should -Contain 'TSW_SETUP_MAX_CONCURRENCY/u'
        $keys | Should -Contain 'TSW_DEPLOYMENT_VERIFY_TIMEOUT_SECONDS/u'
    }

    It 'rejects secrets, consent switches, routing and malformed values' {
        foreach ($key in 'PATH','TSW_INFRA_ROOT','TSW_LXC_ALLOW_PRIVILEGED_SWARM_INGRESS','TSW_INFISICAL_AUTH_SECRET') {
            $config = @{version=1;environment=@{$key='private-marker'}}
            { Set-TswGuestEnvironment ([Diagnostics.ProcessStartInfo]::new()) $config } |
                Should -Throw '*Unsupported WSL environment key*'
        }
        foreach ($bad in "1`n2", 'https://user:private-marker@example.invalid') {
            $config = @{version=1;environment=@{TSW_PULSAR_ADMIN_URL=$bad}}
            $start = [Diagnostics.ProcessStartInfo]::new()
            $start.Environment.Clear()
            { Set-TswGuestEnvironment $start $config } | Should -Throw '*Invalid WSL environment value*'
        }
    }

    It 'returns usage and refusal codes without echoing unsafe arguments' {
        $pwsh = (Get-Process -Id $PID).Path
        $output = & $pwsh -NoProfile -File $wrapper -DryRun -Distro Test-Guest -LinuxUser operator -Repository '/mnt/c/private-marker' 2>&1
        $LASTEXITCODE | Should -Be 2
        "$output" | Should -Not -Match 'private-marker'
        $output = & $pwsh -NoProfile -File $wrapper -Update -SourceRevision private-marker -TargetRevision unknown 2>&1
        $LASTEXITCODE | Should -Be 3
        "$output" | Should -Not -Match 'private-marker'
    }

    It 'challenges the live bridge in the selected logon before node dispatch' {
        $target = @{ Distro = 'Selected'; LinuxUser = 'operator'; Repository = '/home/operator/helper' }
        $argv = Get-TswGuestArguments $target ('a' * 40) SessionInventory '1-245'
        $argv[15] | Should -BeExactly 'SessionInventory'
        $argv[16] | Should -BeExactly '1-245'
        $argv[9] | Should -Match 'modules.tsw_windows_wsl.session_inventory'
        $session = Get-Content "$PSScriptRoot/../session_start.ps1" -Raw
        $session | Should -Match '(?s)Start-TswStdioBridge.*SessionInventory.*Test-TswStdioBridge.*SessionNodes'
        $session | Should -Not -Match 'result\.json'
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
            Facts = { @{
                Workstation=$true; Build=22631; Architecture='X64'; Virtualization=$true
                Features=@{VirtualMachinePlatform=$true; 'Microsoft-Windows-Subsystem-Linux'=$true}
                PendingRestart=$false; WslVersion='2.5.1'; Administrator=$false; OccupiedTcpPorts=@(443)
                CpuThreads=8; MemoryBytes=16GB; FreeDiskBytes=150GB
            } }
            Baseline = { Get-TswClassicBaseline }
            Bridge = { @{Status='mapped'} }
            StartBridge = { $calls.Add('StartBridge') }
            Access = { 'ready' }
            GuestReport = { param($target,$pin,$id)
                $calls.Add('GuestReport')
                if ($pin -cne ('a' * 40) -or $target.Distro -cne 'Test-Guest') { throw 'pin' }
                @{
                    check_id=$id; memory=8GB; threads=4; free=100GB; ubuntu='24.04'; python='3.12.3'
                    address='192.0.2.1'; systemd=$true; incus=$true; recovery='committed'; nodes='running'
                    log='password=log-secret'; environment=$env:TSW_TEST_SECRET
                    event='{"check_id":"ID","operation":"verify","status":"SUCCESS","environment":"wsl2","reason":"bridge_verified"}'.Replace('ID',$id)
                } | ConvertTo-Json -Compress
            }
            Revision = { $calls.Add('Revision'); 'a' * 40 }
            Session = { $calls.Add('Session'); $true }
            UpdateSnapshot = { $calls.Add('Snapshot'); 'A' * 64 }
            Running = { $calls.Add('Running'); $true }
            Verify = { param($target, $pin)
                $calls.Add('Verify')
                return $target.Distro -ceq 'Test-Guest' -and $target.LinuxUser -ceq 'operator' -and
                    $target.Repository -ceq '/home/operator/tsw' -and $pin -ceq ('a' * 40)
            }
        }
    }

    It 'guides only empty input and rejects target-only and conflicting modes before inspection' {
        (New-TswSetupPlan @{}).Mode | Should -BeExactly 'Guided'
        (New-TswSetupPlan @{ ApproveProvision = $true }).Code | Should -Be 2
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

    It 'reports only verified routes and recommends diagnosis after failed client access' {
        $fake.Access = { param($service) if ($service -eq 'nexus') { 'dns' } else { 'ready' } }
        $result = Get-TswGuidedCompletion $options $fake
        $result.Code | Should -Be 1
        $result.Message | Should -Match 'Installation committed'
        $result.Message | Should -Match 'https://portainer.tsw.local/'
        $result.Message | Should -Match 'Access incomplete for nexus: dns'
        $result.Message | Should -Not -Match 'https://nexus|log-secret|-Install\b'
        $result.Message | Should -Match '-Diagnose'
        $calls | Should -Not -Contain 'StartBridge'
    }

    Context 'read-only guided completion' {
        BeforeEach {
            Mock Write-TswCheckpoint { throw 'unexpected write' }
            $fake.Linux = { $calls.Add('Linux'); throw 'unexpected mutation' }
        }

        AfterEach {
            Should -Invoke Write-TswCheckpoint -Exactly -Times 0
            $calls | Should -Not -Contain 'Linux'
            $calls | Should -Not -Contain 'StartBridge'
        }

        It 'reports all five verified services and the protected path without values' {
            $result = Get-TswGuidedCompletion $options $fake
            $result.Code | Should -Be 0
            $result.Message | Should -Match 'Installation committed in Test-Guest'
            $result.Message | Should -Match '/home/operator/tsw/\.tiny-swarm-world/local/live-installation\.env'
            foreach ($service in 'portainer','nexus','infisical','service-access','traefik') {
                $result.Message | Should -Match ([regex]::Escape("Reachable: https://$service.tsw.local/"))
            }
            $result.Message | Should -Not -Match 'log-secret|password=|-Diagnose'
        }

        It 'keeps a confirmed installation separate from missing and unknown access findings' {
            Mock Invoke-TswDiagnosis {
                @{ Report = @{
                    Linux = @{ Recovery = 'committed' }; AccessStatus = 'probed'
                    Access = @{ nexus = 'password=secret'; portainer = 'ready'; foreign = 'ready' }
                } }
            }
            $result = Get-TswGuidedCompletion $options $fake
            $result.Code | Should -Be 1
            $result.Message | Should -Match 'Installation committed'
            $result.Message | Should -Match 'Access incomplete for nexus: unverified'
            $result.Message | Should -Match 'Access incomplete for traefik: unverified'
            $result.Message | Should -Match '-Diagnose'
            $result.Message | Should -Not -Match 'secret|foreign|https://nexus|-Install\b'
        }

        It 'withholds completion and URLs for <fault> recovery evidence' -ForEach @(
            @{ fault = 'unavailable' }, @{ fault = 'unknown' }, @{ fault = 'exception' }
        ) {
            $fake.Fault = $fault
            Mock Invoke-TswDiagnosis {
                if ($Adapters.Fault -eq 'exception') { throw 'password=secret' }
                $recovery = if ($Adapters.Fault -eq 'unknown') { 'password=secret' } else { $null }
                @{ Report = @{
                    Linux = @{ Recovery = $recovery }; AccessStatus = 'probed'
                    Access = @{ portainer = 'ready' }
                } }
            }
            $result = Get-TswGuidedCompletion $options $fake
            $result.Code | Should -Be 1
            $result.Message | Should -Match 'Installation status unverified'
            $result.Message | Should -Match 'Access verification incomplete.*-Diagnose'
            $result.Message | Should -Not -Match 'committed|https://|secret|-Install\b'
        }
    }

    Context 'Guided handoff' {
        BeforeEach {
            $approved = @{
                Status = 'verified'; Revision = 'a' * 40; Id = [guid]::NewGuid().ToString('B'); Digest = 'b' * 64
            }
            $guidText = ([guid]$approved.Id).ToString('D')
            $owned = @{
                ExpectedPath = 'dedicated'
                Target = @{ Name = 'TSW-Ubuntu'; Version = 2; Id = $approved.Id; Path = 'dedicated' }
                Record = @{
                    Version = 1; Status = 'verified'; Revision = $approved.Revision; Id = $approved.Id
                    UbuntuSha256 = $approved.Digest; Distro = 'TSW-Ubuntu'; LinuxUser = 'tswoperator'
                }
            }
            $fake.Registration = { $guidText }
            $fake.Inventory = { $owned }
            $fake.BusyPorts = {}
            $fake.GuestTools = { 0 }
            $fake.Stage = { param($target,$pin) $calls.Add("stage/$pin") }
            $fake.Linux = { param($target) $calls.Add($target.Mode); 0 }
            $fake.Verify = { $true }
            $fake.GuestReport = { throw 'Report unavailable' }
        }

        It 'binds guided completion to the approved target and both checkpoints (<scenario>)' -ForEach @(
            @{ scenario = 'verified' }, @{ scenario = 'before' }, @{ scenario = 'after' },
            @{ scenario = 'revision' }, @{ scenario = 'prepare' }, @{ scenario = 'install' }
        ) {
            $target = @{
                Guided = $true; Approval = $approved; Registration = $guidText
                Distro = 'TSW-Ubuntu'; LinuxUser = 'tswoperator'; Repository = '/home/tswoperator/Tiny-Swarm-World'
            }
            $fake.Completion = @{
                Revision = $approved.Revision; Windows = @{ prepare = 'returned'; install = 'returned' }
                Linux = @{ Recovery = 'committed' }; AccessStatus = 'probed'
                Access = @{ portainer = 'ready'; nexus = 'ready'; infisical = 'ready'; 'service-access' = 'ready'; traefik = 'ready' }
            }
            $fake.Drift = $scenario
            if ($scenario -eq 'before') { $fake.Registration = { 'changed' } }
            if ($scenario -eq 'revision') { $fake.Completion.Revision = 'd' * 40 }
            if ($scenario -in 'prepare','install') { $fake.Completion.Windows[$scenario] = 'started' }
            Mock Invoke-TswDiagnosis {
                if ($Adapters.Drift -eq 'after') { $Adapters.Registration = { 'changed' } }
                @{ Report = $Adapters.Completion }
            }
            $result = Get-TswGuidedCompletion $target $fake
            if ($scenario -eq 'verified') {
                $result.Code | Should -Be 0
                $result.Message | Should -Match 'Installation committed'
                $result.Message | Should -Match 'Reachable: https://portainer'
            } else {
                $result.Code | Should -Be 1
                $result.Message | Should -Not -Match 'committed|https://'
                $result.Message | Should -Match 'Access verification incomplete.*-Diagnose'
            }
            Should -Invoke Invoke-TswDiagnosis -Exactly -Times ([int]($scenario -ne 'before'))
        }

        It 'stops on busy ports before staging a workspace' {
            $fake.BusyPorts = { 443 }
            $fake.Bridge = { @{ Status = 'conflict' } }
            $result = Invoke-TswGuidedHandoff $fake $approved
            $result.Code | Should -Be 1
            $result.Message | Should -Match 'LocalPort 443'
            $calls | Should -Not -Contain "stage/$($approved.Revision)"
        }

        It 'holds the setup lock through staging and blocks a changed owner before binding' {
            $fake.Stage = {
                try {
                    $second = Open-TswSetupLock $stateRoot
                    $second.Dispose()
                } catch [IO.IOException] { $calls.Add('locked') }
                $owned.Target.Path = 'private-other-path'
            }
            $result = Invoke-TswGuidedHandoff $fake $approved
            $result.Code | Should -Be 1
            $result.Message | Should -Not -Match 'private-other-path'
            $calls | Should -Contain 'locked'
            $calls | Should -Not -Contain 'Bind'
        }

        It 'rejects a checkout change between binding and preview' {
            $fake.Revision = { if ($calls.Contains('Bind')) { 'c' * 40 } else { 'a' * 40 } }
            $result = Invoke-TswGuidedHandoff $fake $approved
            $result.Code | Should -Be 1
            $result.Message | Should -Match 'approved checkout'
            $calls | Should -Contain 'Bind'
            $calls | Should -Not -Contain 'PreviewLinux'
        }

        It 'rechecks the guest under the preparation lock before starting the bridge' {
            $fake.Running = {
                if ($calls.Contains('PreviewLinux')) { $owned.Record.LinuxUser = 'other' }
                $true
            }
            (Invoke-TswGuidedHandoff $fake $approved).Code | Should -Be 1
            $calls | Should -Contain 'PreviewLinux'
            $calls | Should -Not -Contain 'StartBridge'
            $calls | Should -Not -Contain 'PrepareLinux'
        }

        It 'skips a preparation completed by another wrapper after preview' {
            $fake.Linux = {
                param($target, $pin)
                $calls.Add($target.Mode)
                if ($target.Mode -eq 'PreviewLinux') {
                    $record = Get-TswCheckpointRecord $target $pin $guidText prepare
                    $record.Phase = 'returned'
                    Write-TswCheckpoint (Join-Path $stateRoot 'TSW-Ubuntu.prepare.json') (ConvertTo-Json $record -Compress) $false
                }
                0
            }
            $result = Invoke-TswGuidedHandoff $fake $approved
            $calls | Should -Not -Contain 'PrepareLinux'
            $calls | Should -Contain 'Install'
            @($calls | Where-Object { $_ -eq 'StartBridge' }).Count | Should -Be 1
        }

        It 'offers a fresh session only for preparation exit 3 at <pauseAt>' -ForEach @(
            @{ pauseAt = 'PreviewLinux' }, @{ pauseAt = 'PrepareLinux' }, @{ pauseAt = 'Install' }
        ) {
            $fake.Linux = {
                param($target)
                $calls.Add($target.Mode)
                if ($target.Mode -eq $pauseAt) { return 3 }
                0
            }
            $result = Invoke-TswGuidedHandoff $fake $approved
            $result.Code | Should -Be 3
            if ($pauseAt -eq 'Install') {
                $result.Message | Should -Match 'Blocked during Install'
            } else {
                $result.Message | Should -Match 'fresh WSL session.*setup_wsl'
                $calls | Should -Not -Contain 'Install'
                if ($pauseAt -eq 'PrepareLinux') {
                    (Get-Content "$stateRoot/TSW-Ubuntu.prepare.json" -Raw | ConvertFrom-Json).Phase | Should -Be 'started'
                }
            }
        }

        It 'leaves an interrupted install to Linux reconciliation on the next guided run' {
            $fake.Linux = {
                param($target)
                $calls.Add($target.Mode)
                if ($target.Mode -eq 'Install' -and !$calls.Contains('interrupted')) {
                    $calls.Add('interrupted')
                    return 130
                }
                0
            }
            (Invoke-TswGuidedHandoff $fake $approved).Code | Should -Be 130
            $result = Invoke-TswGuidedHandoff $fake $approved
            $result.Message | Should -Match 'Access verification incomplete'
            @($calls | Where-Object { $_ -eq 'Install' }).Count | Should -Be 2
            @($calls | Where-Object { $_ -eq 'PrepareLinux' }).Count | Should -Be 1
            $calls | Should -Not -Contain 'Resume'
        }

        It 'stages once and resumes a returned install without repeating preparation' {
            foreach ($attempt in 1,2) {
                $result = Invoke-TswGuidedHandoff $fake $approved
                $result.Message | Should -Match 'Access verification incomplete'
            }
            @($calls | Where-Object { $_ -eq "stage/$($approved.Revision)" }).Count | Should -Be 1
            foreach ($mode in 'Bind','PreviewLinux','PrepareLinux','Install','Resume') {
                @($calls | Where-Object { $_ -eq $mode }).Count | Should -Be 1
            }
        }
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

    It 'rejects malformed or ambiguous grants before host inspection' {
        $options.Update = $true
        $original = Read-TswPolicyText 'infra/config/product-releases.json'
        Mock Read-TswPolicyText { $original } -ParameterFilter { $RelativePath -eq 'infra/config/product-releases.json' }
        Mock Read-TswPolicyText { $invalid } -ParameterFilter { $RelativePath -eq 'src/product-successors.json' }
        foreach ($invalid in @(
            '{"schema_version":2,"schema_version":2,"wsl_successors":[]}',
            '{"schema_version":1,"wsl_successors":[]}',
            '{"schema_version":2,"wsl_successors":[{}]}'
        )) {
            $result = Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake
            $result.Code | Should -Be 3
            $result.Message | Should -Match 'policy unavailable'
        }
        $calls.Count | Should -Be 0
    }

    It 'keeps native grants independent and rejects package downgrades for all platforms' {
        $original = Read-TswPolicyText 'infra/config/product-releases.json'
        $entry = @{tag='fixture'; revision=('e'*40); package_version='0.6.3'
                   dependency_lock=('sha256:' + 'a'*64); readers=@(1,2)
                   native_linux='execute'; wsl2='none'; windows='none'}
        Mock Read-TswPolicyText { $original } -ParameterFilter { $RelativePath -eq 'infra/config/product-releases.json' }
        Mock Read-TswPolicyText {
            @{schema_version=2; wsl_successors=@($entry)} | ConvertTo-Json -Depth 5
        } -ParameterFilter { $RelativePath -eq 'src/product-successors.json' }
        $policy = Read-TswReleasePolicy
        $policy.Preview.Count | Should -Be 0
        $policy.Execute.Count | Should -Be 0
        $entry.windows = 'preview'
        { Read-TswReleasePolicy } | Should -Throw
        $entry.wsl2 = 'preview'
        $policy = Read-TswReleasePolicy
        $policy.Tags[$entry.revision] | Should -Be 'fixture'
        $policy.Execute.Count | Should -Be 0
        foreach ($version in '0.6.2','0.06.3','0.6.3rc1','0.6','0.6.3.0') {
            $entry.package_version = $version
            { Read-TswReleasePolicy } | Should -Throw
        }
        $entry.package_version = '0.6.10'
        (Read-TswReleasePolicy).Preview.Count | Should -Be 1
        $calls.Count | Should -Be 0
    }

    It 'blocks unavailable policy before host inspection' {
        Mock Read-TswReleasePolicy { throw 'unavailable' }
        $options.Update = $true
        $result = Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake
        $result.Code | Should -Be 3
        $result.Message | Should -Match 'policy unavailable'
        $calls.Count | Should -Be 0
    }

    It 'rejects unknown, reversed and unapproved updates before host inspection' {
        $options.Update = $true
        $source = '346f4a43dbdc43380e7bc703ab185bc06746965b'
        $target = 'b3de7fa16e24c5702d61f855851c6c3255871489'
        foreach ($pair in @(@('', ''), @($target, $source), @($source, $source), @(('a' * 40), $target))) {
            $options.SourceRevision, $options.TargetRevision = $pair
            (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 3
        }
        $options.SourceRevision = $source
        $options.InstallationRepository = '/home/operator/installed'
        (New-TswSetupPlan $options).Code | Should -Be 2
        $options.ApproveRelayInspection = $true
        $options.RecoverUpdate = $true
        $options.AdoptionManifest = '/home/operator/inventory.json'
        (New-TswSetupPlan $options).Code | Should -Be 2
        $options.Update = $false
        $options.Install = $true
        (New-TswSetupPlan $options).Code | Should -Be 2
        $calls.Count | Should -Be 0
    }

    It 'requires ordinal revision matches and never prints untrusted input' {
        $options.Update = $true
        $options.ApproveRelayInspection = $true
        $options.InstallationRepository = '/home/operator/installed'
        $options.SourceRevision = '346f4a43dbdc43380e7bc703ab185bc06746965b'
        $options.TargetRevision = 'b3de7fa16e24c5702d61f855851c6c3255871489'
        (New-TswSetupPlan $options).Code | Should -Be 0
        foreach ($field in 'SourceRevision', 'TargetRevision') {
            $pin = $options[$field]
            foreach ($value in @(($pin + [char]0x200B), ($pin + [char]0), ($pin + "`n"),
                    $pin.ToUpperInvariant(), "untrusted`ntext")) {
                $request = $options.Clone()
                $request[$field] = $value
                $result = Invoke-TswSetupPlan (New-TswSetupPlan $request) $fake
                $result.Code | Should -Be 3
                $result.Message | Should -Match 'unknown revision'
                $result.Message.Contains($value) | Should -BeFalse
            }
        }
        $options.SourceRevision = '1780746861b9e09ed3abf4717ee63229a1819a15'
        $result = Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake
        $result.Code | Should -Be 3
        $result.Message | Should -Match 'Requested package 0\.6\.3 .* -> release 0\.5\.0'
        $result.Message | Should -Match 'Manifest not checked'
        $calls.Count | Should -Be 0
    }

    It 'distinguishes Beta-1 revisions without admitting any pair or inspecting the host' {
        $labels = Get-Content -Raw "$PSScriptRoot/revision_labels.json" | ConvertFrom-Json -AsHashtable
        $options.Update = $true
        foreach ($from in $labels.Keys) {
            foreach ($to in $labels.Keys) {
                $options.SourceRevision = $from
                $options.TargetRevision = $to
                $result = Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake
                $result.Code | Should -Be 3
                $result.Message.Contains("Requested $($labels[$from]) -> $($labels[$to]).") | Should -BeTrue
            }
            foreach ($near in @($from.Substring(0, 8), ($from + [char]0x200B), $from.ToUpperInvariant())) {
                $options.SourceRevision = $options.TargetRevision = $near
                $result = Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake
                $result.Code | Should -Be 3
                $result.Message | Should -Match 'Requested unknown revision -> unknown revision'
            }
        }
        $calls.Count | Should -Be 0
    }

    It 'rejects the isolated RC11 upgrade pair before host inspection' {
        $options.Update = $true
        $options.SourceRevision = '1780746861b9e09ed3abf4717ee63229a1819a15'
        $options.TargetRevision = '2d61fc2fe489c65f95a70b5241166f3dd2572e8b'
        $options.InstallationRepository = '/home/operator/installed'
        $options.ApproveRelayInspection = $true
        foreach ($mode in 'preview', 'apply', 'recover') {
            $options.ApplyUpdate = $mode -ne 'preview'
            $options.RecoverUpdate = $mode -eq 'recover'
            (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 3
        }
        $calls.Count | Should -Be 0
    }

    It 'hands off only an initial preview for a reviewed successor SHA' {
        Mock Get-TswSuccessorPreviewPins { 'd' * 40 }
        $options.Update = $true
        $options.SourceRevision = '1780746861b9e09ed3abf4717ee63229a1819a15'
        $options.TargetRevision = 'd' * 40
        $options.InstallationRepository = '/home/operator/installed'
        $options.InfrastructureRoot = '/home/operator/infra'
        $options.ApproveRelayInspection = $true
        foreach ($field in 'ApplyUpdate','RecoverUpdate','AdoptionManifest') {
            $bad = $options.Clone()
            $bad[$field] = $true
            (Invoke-TswSetupPlan (New-TswSetupPlan $bad) $fake).Code | Should -Be 3
        }
        foreach ($pin in @(('D' * 40), ('d' * 8), (('d' * 40) + [char]0x200B))) {
            $bad = $options.Clone()
            $bad.TargetRevision = $pin
            (Invoke-TswSetupPlan (New-TswSetupPlan $bad) $fake).Code | Should -Be 3
        }
        $calls.Count | Should -Be 0
        $plan = New-TswSetupPlan $options
        $plan.Code | Should -Be 0
        $plan.SuccessorPreview | Should -BeTrue
        { Get-TswGuestArguments $plan ('a' * 40) Update '-' } | Should -Throw '*attested*'
        $fake.UpdateSnapshot = {
            $calls.Add('Snapshot')
            @{ Snapshot = 'A' * 64; Correlation = 'b' * 64; Services = 'c' * 64 }
        }
        $fake.Linux = { param($guestPlan, $revision)
            $calls.Add('Linux')
            $guestPlan.SessionCorrelation | Should -BeExactly ('b' * 64)
            0
        }
        $probe = $plan.Clone()
        $probe.SessionCorrelation = 'b' * 64
        $argv = Get-TswGuestArguments $probe ('a' * 40) Update '-'
        $argv[18] | Should -BeExactly $options.SourceRevision
        $argv[19] | Should -BeExactly $options.TargetRevision
        $argv | Should -Contain '--inspect-relay'
        $argv | Should -Contain $options.InfrastructureRoot
        $argv | Should -Not -Contain '--apply'
        $argv | Should -Not -Contain '--resume'
        $argv | Should -Contain '--session-correlation'
        (Invoke-TswSetupPlan $plan $fake).Code | Should -Be 0
        ($calls -join ',') | Should -Be 'Revision,Snapshot,Running,Verify,Snapshot,Linux,Snapshot'
        $plan.ContainsKey('SessionCorrelation') | Should -BeFalse
        $calls.Clear()
        $fake.UpdateSnapshot = {
            $calls.Add('Snapshot')
            $correlation = if ($calls.Contains('Verify')) { 'd' * 64 } else { 'b' * 64 }
            @{ Snapshot = 'A' * 64; Correlation = $correlation; Services = 'c' * 64 }
        }
        (Invoke-TswSetupPlan $plan $fake).Code | Should -Be 1
        $calls | Should -Not -Contain 'Linux'
    }

    Context 'Reviewed successor execution' {
        BeforeEach {
            $options.Update = $true
            $options.SourceRevision = '1780746861b9e09ed3abf4717ee63229a1819a15'
            $options.TargetRevision = 'd' * 40
            $options.InstallationRepository = '/home/operator/installed'
            $options.ApproveRelayInspection = $true
            $options.ApplyUpdate = [switch]$true
            $options.RecoverUpdate = $false
            $options.AdoptionManifest = ''
            Mock Get-TswSuccessorExecutionPins { 'd' * 40 }
        }

        It 'requires a unique matching preview pin before any host access' {
            (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 3
            Mock Get-TswSuccessorPreviewPins { 'd' * 40 }
            Mock Get-TswSuccessorExecutionPins { 'd' * 40; 'd' * 40 }
            (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 3
            $calls.Count | Should -Be 0
        }

        It 'refuses adoption, unapproved recovery and unpinned recovery inputs' {
            Mock Get-TswSuccessorPreviewPins { 'd' * 40 }
            $options.AdoptionManifest = '/home/operator/inventory'
            (New-TswSetupPlan $options).Code | Should -Be 3
            $options.AdoptionManifest = ''
            $options.RecoverUpdate = $true
            foreach ($approval in 'ApplyUpdate','ApproveRelayInspection') {
                $bad = $options.Clone()
                $bad[$approval] = $false
                (New-TswSetupPlan $bad).Code | Should -Be 2
            }
            $options.InfrastructureRoot = '/home/operator/infra'
            (New-TswSetupPlan $options).Code | Should -Be 2
        }

        It 'binds apply and recovery to the same attested task and refuses post-handoff drift' {
            Mock Get-TswSuccessorPreviewPins { 'd' * 40 }
            $fake.UpdateSnapshot = {
                $calls.Add('Snapshot')
                $services = if ($drift -and $calls.Contains('Linux')) { 'e' * 64 } else { 'c' * 64 }
                @{ Snapshot = 'A' * 64; Correlation = 'b' * 64; Services = $services }
            }
            $fake.Linux = { param($guestPlan, $revision)
                $calls.Add('Linux')
                $argv = Get-TswGuestArguments $guestPlan $revision Update '-'
                $argv | Should -Contain '--inspect-relay'
                $argv | Should -Contain '--session-correlation'
                $argv | Should -Contain ('b' * 64)
                $argv | Should -Contain '--apply'
                ($argv -contains '--resume') | Should -Be $recover
                0
            }
            foreach ($recover in $false, $true) {
                $options.RecoverUpdate = $recover
                $plan = New-TswSetupPlan $options
                $plan.SuccessorExecution | Should -BeTrue
                { Get-TswGuestArguments $plan ('a' * 40) Update '-' } | Should -Throw '*attested*'
                $bad = $plan.Clone()
                $bad.SessionCorrelation = 'b' * 64
                $bad.TargetRevision = 'e' * 40
                { Get-TswGuestArguments $bad ('a' * 40) Update '-' } | Should -Throw '*reviewed*'
                foreach ($drift in $false, $true) {
                    $calls.Clear()
                    $result = Invoke-TswSetupPlan $plan $fake
                    $result.Code | Should -Be ([int]$drift)
                    if ($drift) { $result.Message | Should -Match 'Linux may have committed' }
                    ($calls -join ',') | Should -Be 'Revision,Snapshot,Running,StartBridge,Verify,Snapshot,Linux,Snapshot'
                }
            }
        }
    }

    It 'rechecks session and bridge on interruption, recovery and repeat without registering anything' {
        $options.Update = $true
        $options.SourceRevision = '346f4a43dbdc43380e7bc703ab185bc06746965b'
        $options.TargetRevision = 'b3de7fa16e24c5702d61f855851c6c3255871489'
        $options.InstallationRepository = '/home/operator/old checkout'
        $options.ApproveRelayInspection = $true
        $options.ApplyUpdate = $true
        $options.RecoverUpdate = $false
        $options.AdoptionManifest = ''
        $fake.Linux = { $calls.Add('Linux'); 130 }
        $plan = New-TswSetupPlan $options
        (Invoke-TswSetupPlan $plan $fake).Code | Should -Be 130
        $fake.Linux = { $calls.Add('Linux'); 0 }
        foreach ($recover in $true, $false) {
            $options.RecoverUpdate = $recover
            $plan = New-TswSetupPlan $options
            $argv = Get-TswGuestArguments $plan ('a' * 40) Update '-'
            $argv[17] | Should -BeExactly $options.InstallationRepository
            $argv | Should -Contain '--inspect-relay'
            $argv | Should -Contain '--apply'
            ($argv -contains '--resume') | Should -Be $recover
            (Invoke-TswSetupPlan $plan $fake).Code | Should -Be 0
        }
        ($calls -join ',') | Should -Be (('Revision,Snapshot,Running,StartBridge,Verify,Snapshot,Linux,Snapshot,' * 3).TrimEnd(','))
        $fake.UpdateSnapshot = { throw 'foreign task' }
        (Invoke-TswSetupPlan $plan $fake).Code | Should -Be 1
        $calls[-1] | Should -Be 'Revision'
    }

    It 'blocks a different valid session after verification before Linux runs' {
        $plan = @{ Mode = 'Update'; Code = 0 }
        $fake.Verify = { $calls.Add('Verify'); $true }
        $fake.UpdateSnapshot = { if ($calls.Contains('Verify')) { 'B' * 64 } else { 'A' * 64 } }
        $fake.Linux = { $calls.Add('Linux'); 0 }
        (Invoke-TswSetupPlan $plan $fake).Code | Should -Be 1
        $calls | Should -Not -Contain 'Linux'
    }

    It 'reports drift after Linux once and preserves failure or interruption codes' {
        $plan = @{ Mode = 'Update'; Code = 0 }
        $fake.Verify = { $true }
        foreach ($exitCode in 0, 130, 2, 'throw') {
            $calls.Clear()
            $fake.UpdateSnapshot = {
                $calls.Add('Snapshot')
                if (!$calls.Contains('Linux')) { return 'A' * 64 }
                if ($exitCode -eq 2) { throw 'private' }
                return 'B' * 64
            }
            $fake.Linux = {
                $calls.Add('Linux')
                if ($exitCode -eq 'throw') { throw 'private' }
                return $exitCode
            }
            $result = Invoke-TswSetupPlan $plan $fake
            $expected = if ($exitCode -in 130, 2) { $exitCode } else { 1 }
            $result.Code | Should -Be $expected
            $result.Message | Should -Match 'Linux may have committed'
            $result.Message | Should -Not -Match 'private'
            ($calls -join ',') | Should -Be 'Revision,Snapshot,Running,Snapshot,Linux,Snapshot'
        }
    }

    It 'requires a single root task across visible folders when the session is managed' {
        function Get-ScheduledTask { param($ErrorAction) $inventory }
        $root = [pscustomobject]@{ TaskName = 'Selected'; TaskPath = '\' }
        $nested = [pscustomobject]@{ TaskName = 'Selected'; TaskPath = '\Other\' }
        $inventory = @([pscustomobject]@{ TaskName = 'Different'; TaskPath = '\' })
        Get-TswUpdateTask Selected | Should -BeNullOrEmpty
        $inventory += $root
        (Get-TswUpdateTask Selected).TaskPath | Should -BeExactly '\'
        $inventory += $nested
        { Get-TswUpdateTask Selected } | Should -Throw '*Ambiguous*'
        $inventory = @($nested)
        { Get-TswUpdateTask Selected } | Should -Throw '*Ambiguous*'
    }

    It 'distinguishes a missing optional task, replacement, state and registration changes' {
        function Export-ScheduledTask { param($TaskName, $TaskPath, $ErrorAction) $definition }
        $definition = '<Task/>'
        $guest = [pscustomobject]@{ DistributionName = 'Selected'; Version = 2; PSChildName = [guid]::NewGuid() }
        $task = [pscustomobject]@{ TaskName = 'Test'; State = 'Running' }
        $empty = Get-TswUpdateSnapshot @($guest) Selected $null
        $before = Get-TswUpdateSnapshot @($guest) Selected $task
        $before | Should -Match '^[A-F0-9]{64}$'
        $empty | Should -Not -Be $before
        (Get-TswUpdateSnapshot @($guest) Selected $task) | Should -BeExactly $before
        $task.State = 'Ready'
        (Get-TswUpdateSnapshot @($guest) Selected $task) | Should -Not -Be $before
        $task.State = 'Running'
        $definition = '<Task changed="true"/>'
        (Get-TswUpdateSnapshot @($guest) Selected $task) | Should -Not -Be $before
        $guest.PSChildName = [guid]::NewGuid()
        (Get-TswUpdateSnapshot @($guest) Selected $null) | Should -Not -Be $empty
        { Get-TswUpdateSnapshot @($guest, $guest) Selected $null } | Should -Throw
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
        ($calls -join '/') | Should -Be 'Revision/Running/Session/GuestReport'
    }

    It 'rejects reporting outside diagnosis' {
        $options.DryRun = $options.SanitizedReport = $true
        (New-TswSetupPlan $options).Code | Should -Be 2
    }

    It 'sanitizes both outputs and never dispatches repairs' {
        $options.Diagnose = $true
        $options.Repository = '/home/operator/argument-secret'
        $fake.Linux = { $calls.Add('repair'); throw 'repair' }
        $old = $env:TSW_TEST_SECRET
        try {
            $env:TSW_TEST_SECRET = 'environment-secret'
            foreach ($json in $true,$false) {
                $options.SanitizedReport = $json
                foreach ($fault in 'missing','conflict','permission','certificate','warmup','healthy') {
                    $adapters = $fake.Clone()
                    if ($fault -in 'missing','conflict') { $adapters.Bridge = { @{Status=$fault} } }
                    if ($fault -eq 'permission') { $adapters.StateRoot = { throw [UnauthorizedAccessException]::new('permission-secret') } }
                    if ($fault -in 'certificate','warmup') { $adapters.Access = { $fault } }
                    $result = Invoke-TswSetupPlan (New-TswSetupPlan $options) $adapters
                    $result.Code | Should -Be ([int]($fault -ne 'healthy'))
                    $result.ContainsKey('Report') | Should -Be $json
                    $text = $result | ConvertTo-Json -Depth 8
                    $text | Should -Not -Match 'secret|192\.0\.2'
                    if ($fault -ne 'healthy') { $text | Should -Match $fault }
                }
            }
        } finally { $env:TSW_TEST_SECRET = $old }
        $calls | Should -Not -Contain 'repair'
    }

    It 'requires verified ownership of the Windows loopback listeners' {
        $listener = [Net.IPEndPoint]::new([Net.IPAddress]::Loopback,443)
        (Resolve-TswBridgeRoute @($listener)).Status | Should -Be 'conflict'
        (Resolve-TswBridgeRoute @()).Status | Should -Be 'missing'
        Mock Test-TswStdioBridge { $true }
        $registration = [guid]::NewGuid().ToString('D')
        (Resolve-TswBridgeRoute @($listener) $options ('a' * 40) $registration).Status | Should -Be 'mapped'
        (Resolve-TswBridgeRoute @($listener,$listener) $options ('a' * 40) $registration).Status | Should -Be 'conflict'
        Should -Invoke Test-TswStdioBridge -Times 1 -Exactly
    }

    It 'rejects ambiguous admission before guest dispatch' {
        $options.Diagnose = $true
        foreach ($stage in 'Running','Session') {
            $bad = $fake.Clone()
            $bad[$stage] = { 'False' }
            (Invoke-TswSetupPlan (New-TswSetupPlan $options) $bad).Code | Should -Be 1
        }
        $calls | Should -Not -Contain 'GuestReport'
    }

    It 'separates adapter failure and blocked recovery' {
        $options.Diagnose = $true
        $original = $fake.GuestReport
        $fake.Access = { $calls.Add('access'); 'ready' }
        $fake.GuestReport = { param($target,$pin,$id)
            $snapshot = (& $original $target $pin $id) | ConvertFrom-Json
            switch ($fault) {
                'adapter' { $snapshot.event = 'token=secret' }
                'recovery blocked' { $snapshot.recovery = 'blocked'; $snapshot.nodes = 'unchecked' }
                'preparation' { $snapshot.check_id = @($id) }
            }
            $snapshot | ConvertTo-Json -Compress
        }
        foreach ($fault in 'adapter','recovery blocked','preparation') {
            $result = Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake
            $result.Code | Should -Be 1
            $result.Message | Should -Match $fault
            $result.Message | Should -Not -Match 'secret|stale mapping'
        }
        $calls | Should -Not -Contain 'access'
    }

    It 'leaves stale handoff bytes untouched' {
        $options.Diagnose = $true
        $null = New-Item -ItemType Directory $stateRoot
        $path = Join-Path $stateRoot 'Test-Guest.install.json'
        [IO.File]::WriteAllText($path,'stale-secret')
        $result = Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake
        $result.Code | Should -Be 1
        $result.Message | Should -Match 'stale install checkpoint'
        $result.Message | Should -Not -Match 'secret'
        [IO.File]::ReadAllText($path) | Should -BeExactly 'stale-secret'
    }

    It 'checks both Windows listener ownership and guest proof on read-only verification' {
        Mock Get-TswRegistrationId { '00000000-0000-0000-0000-000000000001' }
        Mock Test-TswStdioBridge { $false }
        Mock Test-TswGuestCheckout { $true }
        $adapters = New-TswSetupAdapters
        (& $adapters.Verify $options ('a' * 40)) | Should -BeFalse
        Should -Invoke Test-TswGuestCheckout -Times 0 -Exactly
        Mock Test-TswStdioBridge { $true }
        (& $adapters.Verify $options ('a' * 40)) | Should -BeTrue
        Should -Invoke Test-TswGuestCheckout -Times 1 -Exactly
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

    It 'leaves preview read-only and starts stdio before Linux changes' {
        $fake.Linux = { param($target, $pin) $calls.Add($target.Mode); 17 }
        foreach ($mode in 'PreviewLinux', 'PrepareLinux', 'Install') {
            $calls.Clear()
            $request = $options.Clone()
            $request[$mode] = $true
            (Invoke-TswSetupPlan (New-TswSetupPlan $request) $fake).Code | Should -Be 17
            $prefix = switch ($mode) {
                'Install' { 'Revision/Session/Running/StartBridge/Verify' }
                'PrepareLinux' { 'Revision/Running/StartBridge' }
                'PreviewLinux' { 'Revision/Running' }
            }
            ($calls -join '/') | Should -BeExactly "$prefix/$mode"
        }
    }

    It 'preserves an interrupted repair and resumes instead of replaying a returned install' {
        $fake.Registration = { '00000000-0000-0000-0000-000000000001' }
        $fake.Linux = { param($target) $calls.Add($target.Mode); 130 }
        $options.Install = $true
        (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 130
        $path = Join-Path $stateRoot 'Test-Guest.install.json'
        $before = (Get-FileHash $path).Hash
        $options.Install = $false
        $options.Repair = $true
        (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 130
        (Get-FileHash $path).Hash | Should -BeExactly $before
        $fake.Linux = { param($target) $calls.Add($target.Mode); 0 }
        (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 0
        $options.Repair = $false
        $options.Install = $true
        (Invoke-TswSetupPlan (New-TswSetupPlan $options) $fake).Code | Should -Be 0
        ($calls | Where-Object { $_ -in 'Install','Repair','Resume' }) -join '/' |
            Should -BeExactly 'Install/Repair/Repair/Resume'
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

    It 'rejects a failed bridge start before creating a checkpoint or invoking Linux' {
        $fake.StartBridge = { throw 'Cannot bind port' }
        $fake.Linux = { $calls.Add('Linux'); 0 }
        foreach ($mode in 'Install','PrepareLinux') {
            $request = $options.Clone()
            $request[$mode] = $true
            (Invoke-TswSetupPlan (New-TswSetupPlan $request) $fake).Code | Should -Be 1
        }
        $calls | Should -Not -Contain 'Verify'
        $calls | Should -Not -Contain 'Linux'
        @(Get-ChildItem -LiteralPath $stateRoot -Filter '*.json').Count | Should -Be 0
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
        foreach ($name in 'Revision', 'Session', 'Running', 'GuestReport') {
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
        $calls | Should -Not -Contain 'GuestReport'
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

            It 'keeps the host unchanged on refusal and rechecks after reboot' {
                $sample.Administrator = $false
                $sample.PendingRestart = $true
                $inventory.Confirm = { $calls.Add('confirm'); $false }
                $inventory.Download = { $calls.Add('download') }
                $guided = New-TswSetupPlan @{}
                (Invoke-TswSetupPlan $guided $inventory).Message | Should -Match 'restart Windows.*setup_wsl'
                $calls | Should -Not -Contain 'confirm'
                $sample.PendingRestart = $false
                (Invoke-TswSetupPlan $guided $inventory).Code | Should -Be 130
                $calls | Should -Contain 'confirm'
                foreach ($op in 'save','download','import','operator') { $calls | Should -Not -Contain $op }
            }

            It 'rejects a foreign registration before asking to enable Windows features' {
                $sample.Features.VirtualMachinePlatform = $false
                $state.Target = @{ Name = 'TSW-Ubuntu' }
                $inventory.Confirm = { $calls.Add('confirm'); $true }
                $result = Invoke-TswGuidedSetup $inventory
                $result.Code | Should -Be 1
                $result.Message | Should -Match 'ownership'
                $calls | Should -Not -Contain 'confirm'
                $calls | Should -Not -Contain 'VirtualMachinePlatform'
            }

            It 'rechecks guest ownership under the lock before enabling a feature' {
                $sample.Features.VirtualMachinePlatform = $false
                $inventory.Confirm = { param($message) $calls.Add($message); $true }
                $inventory.StateRoot = { $state.Target = @{ Name = 'TSW-Ubuntu' }; $TestDrive }
                $result = Invoke-TswGuidedSetup $inventory
                $result.Message | Should -Match 'Blocked.*ownership'
                ($calls -join '/') | Should -Match 'Revision a{40}.*Enable VirtualMachinePlatform'
                $calls | Should -Not -Contain 'VirtualMachinePlatform'
            }

            It 'withholds global configuration if the approved checkout changes at lock acquisition' {
                $sample.Administrator = $false
                [IO.File]::WriteAllText($configPath, '')
                $prompts = [System.Collections.Generic.List[string]]::new()
                $inventory.Confirm = { param($text) $prompts.Add($text); $calls.Add('confirm'); $true }
                $inventory.Revision = { if ($calls.Contains('lock')) { 'b' * 40 } else { 'a' * 40 } }
                $inventory.StateRoot = { $calls.Add('lock'); $TestDrive }
                $result = Invoke-TswGuidedSetup $inventory
                $result.Code | Should -Be 1
                $prompts.Count | Should -Be 1
                $prompts[0] | Should -Match ' Apply \{.*\}\?$'
                $proposal = ($prompts[0] -split ' Apply ')[-1].TrimEnd('?') | ConvertFrom-Json
                $proposal.processors | Should -Be '8'
                $proposal.memory | Should -Be '17GB'
                $result.Report.Check | Should -Match 'checkout'
                $calls | Should -Contain 'confirm'
                $calls | Should -Contain 'lock'
                $calls | Should -Not -Contain 'save'
            }

            It 'preserves the approved revision through download and provisioning lock acquisition' {
                $sample.Administrator = $false
                $inventory.Confirm = { $true }
                $inventory.Download = { $calls.Add('download') }
                $inventory.Revision = { if ($calls.Contains('lock')) { 'b' * 40 } else { 'a' * 40 } }
                $inventory.StateRoot = { $calls.Add('lock'); $TestDrive }
                $result = Invoke-TswGuidedSetup $inventory
                $result.Message | Should -Match 'Blocked.*checkout'
                $calls | Should -Contain 'download'
                $calls | Should -Contain 'lock'
                $calls | Should -Not -Contain 'import'
                $calls | Should -Not -Contain 'operator'
            }

            It 'leaves the guest registered when the revision changes during <operation>' -ForEach @(
                @{ operation = 'import' }
                @{ operation = 'operator' }
            ) {
                $sample.Administrator = $false
                $inventory.Confirm = { $true }
                $inventory.Download = { $calls.Add('download') }
                $inventory.Revision = { if ($calls.Contains($operation)) { 'b' * 40 } else { 'a' * 40 } }
                $result = Invoke-TswGuidedSetup $inventory
                $result.Code | Should -Be 1
                $result.Message | Should -Match 'Blocked.*approved Windows checkout'
                $calls | Should -Contain $operation
                if ($operation -eq 'import') { $calls | Should -Not -Contain 'operator' }
                $state.Record.Status | Should -BeExactly 'registered'
                $state.Record.Revision | Should -BeExactly ('a' * 40)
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
    It 'invalidates stale success and releases the startup lock on a changed handoff' {
        $original = $env:LOCALAPPDATA
        try {
            $env:LOCALAPPDATA = $TestDrive
            $root = Join-Path $TestDrive 'TinySwarmWorld/WSL'
            [IO.Directory]::CreateDirectory($root) | Out-Null
            $digest = 'A' * 64
            $result = Join-Path $root 'Selected.session-result'
            Set-TswSessionResult $result $digest 'nodes-verified'
            [IO.File]::WriteAllText((Join-Path $root 'Selected.install.json'), '{}')
            { & "$PSScriptRoot/../session_start.ps1" -Distro Selected -Digest $digest -ApproveRootObservations } |
                Should -Throw '*Session checkpoint changed*'
            Get-TswSessionResult $result $digest | Should -Match 'preflight-unverified'
            (Open-TswSetupLock $root).Dispose()
        } finally { $env:LOCALAPPDATA = $original }
    }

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
        foreach ($status in 'preflight-unverified','nodes-unverified','nodes-verified','nodes-failed') {
            Set-TswSessionResult $path $digest $status
            Get-TswSessionResult $path $digest | Should -Match "reported $status"
            Get-TswSessionResult $path ('E' * 64) | Should -Match 'unavailable'
        }
        Get-TswSessionResult $path $digest -Services | Should -Match 'unavailable'
        Set-TswSessionResult $path $digest 'services-failed'
        Get-TswSessionResult $path $digest -Services | Should -Match 'reported services-failed'
        Set-TswSessionResult $path $digest 'services-failed' -Phase 'before-claim'
        Get-TswSessionResult $path $digest -Services | Should -Match 'reported services-failed\. Phase before-claim\.'
        { Set-TswSessionResult $path $digest 'services-verified' -Phase 'routes' } | Should -Throw
        Get-TswSessionResult $path $digest | Should -Match 'unavailable'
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

    It 'binds current installation recovery to the same revision and an explicit service digest' {
        $target.InstallationRepository = $target.Repository
        $current = "$revision $('b' * 64)"
        { New-TswSessionLink $target $revision $id 'owner' $current } | Should -Throw
        { New-TswSessionLink $target $revision $id 'owner' "$proof $('c' * 64)" } | Should -Throw
        $same = New-TswSessionLink $target $revision $id 'owner' "$current $('c' * 64)"
        $same.Controller | Should -BeExactly $revision
        $same.Services | Should -BeExactly ('c' * 64)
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
