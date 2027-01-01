BeforeAll {
    $module = (Resolve-Path "$PSScriptRoot/..").Path
    $root = (Resolve-Path "$module/../..").Path
    . "$module/setup_plan.ps1"
    . "$module/acceptance_preflight.ps1"
}

Describe 'Pinned acceptance controller' {
    It 'limits fresh upgrade logins to an isolated disposable guest' {
        foreach ($track in 'upgrade','recover_upgrade') {
            $cfg = @{ track=$track; portainer_auth='internal-test'; candidate_directory='product'
                      disposable_guest=$true; remove_disposable_guest=$false }
            Test-TswAcceptanceLogin $cfg | Should -BeTrue
            foreach ($key in 'candidate_directory','disposable_guest','remove_disposable_guest') {
                $changed = $cfg.Clone()
                $changed.Remove($key)
                Test-TswAcceptanceLogin $changed | Should -BeFalse
            }
            $cfg.remove_disposable_guest = 'false'
            Test-TswAcceptanceLogin $cfg | Should -BeFalse
        }
    }

    It 'requires two distinct clean checkouts and a direct sibling name' {
        $controller = (New-Item -ItemType Directory -Path "$TestDrive/controller").FullName
        $candidate = (New-Item -ItemType Directory -Path "$TestDrive/candidate").FullName
        function Get-TswWindowsRevision($Path) {
            if ($Path -eq $controller) { return 'a' * 40 }
            if ($Path -eq $candidate) { return 'b' * 40 }
            throw 'Unexpected checkout'
        }
        $cfg = @{ management='a'*40; candidate='b'*40; candidate_directory='candidate' }
        Get-TswAcceptanceProduct $cfg $controller | Should -Be $candidate
        foreach ($key in 'management','candidate','candidate_directory') {
            $changed = $cfg.Clone()
            $changed[$key] = if ($key -eq 'candidate_directory') { '../candidate' } else { 'c'*40 }
            { Get-TswAcceptanceProduct $changed $controller } | Should -Throw
        }
        $cfg.candidate_directory = 'controller'
        $cfg.candidate = $cfg.management
        { Get-TswAcceptanceProduct $cfg $controller } | Should -Throw
    }
}

Describe 'WSL cold-start route readiness' {
    BeforeAll {
        Copy-Item "$module/lab.ps1" $TestDrive
        Set-Content "$TestDrive/fixtures.ps1" 'param($Step) if ($Step -ne "baseline") { throw "No live fixture" }; @{ready=$true}'
        $file = "$TestDrive/routes.json"
        @{user='test'; repository='/tmp'; hooks_sha256=(Get-FileHash "$TestDrive/fixtures.ps1").Hash
          routes=[ordered]@{nexus=200;traefik=401}} | ConvertTo-Json | Set-Content $file
        $null = . "$TestDrive/lab.ps1" -Phase Baseline -Scenario wsl_restart -Plan $file
    }

    It 'requires a full successful sweep after a transient gateway response' {
        $timer = @{ElapsedMilliseconds=0; Calls=0}
        function Get-LabRouteStatus($Label,$Clock) {
            $Clock.Calls++
            if ($Label -eq 'traefik') { return '401' }
            if ($Clock.Calls -le 2) { return '502' }
            return '200'
        }
        function Start-Sleep($Seconds) { $timer.ElapsedMilliseconds += $Seconds * 1000 }
        Test-LabRoutes $timer | Should -BeTrue
        $timer.Calls | Should -Be 4
        $timer.ElapsedMilliseconds | Should -Be 10000
    }

    It 'rejects <status> on <stage> without sleeping at <elapsed> ms' -ForEach @(
        @{stage='logon';status='transport-error';elapsed=0}
        @{stage='wsl_restart';status='403';elapsed=0}
        @{stage='repeat';status='502';elapsed=0}
        @{stage='reboot';status='503';elapsed=290000}
        @{stage='reboot';status='200';elapsed=300000}
    ) {
        $Scenario = $stage
        function Get-LabRouteStatus($Label,$Clock) { return $Clock.Reply }
        function Start-Sleep { throw 'Unexpected retry' }
        Test-LabRoutes @{ElapsedMilliseconds=$elapsed;Reply=$status} | Should -BeFalse
    }
}

Describe 'WSL-12 technical gate without a live runner' {
    It 'uses the inherited console for both operator prompts and stops on sudo failure' {
        . "$module/provision_adapters.ps1"
        Mock Invoke-TswOperatorPrompt {
            if ($Arguments -contains '/usr/bin/sudo') { return 1 }
            return 0
        }
        { Get-TswUbuntuOperator } | Should -Throw '*Sudo unavailable*'
        Should -Invoke Invoke-TswOperatorPrompt -Exactly -Times 1 -ParameterFilter {
            $Arguments[1] -ceq 'TSW-Ubuntu' -and $Arguments[5] -ceq 'root' -and
            $Arguments[-1] -match 'passwd tswoperator'
        }
        Should -Invoke Invoke-TswOperatorPrompt -Exactly -Times 1 -ParameterFilter {
            $Arguments[1] -ceq 'TSW-Ubuntu' -and $Arguments[5] -ceq 'tswoperator' -and
            $Arguments[7] -ceq '/usr/bin/sudo'
        }
    }

    It 'validates configuration after preparation and before site confirmation (exit <code>)' -ForEach @(
        @{code=0; expected='PreviewLinux,PrepareLinux,ValidateConfiguration,confirm-environment'}
        @{code=17; expected='PreviewLinux,PrepareLinux,ValidateConfiguration'}
    ) {
        $lab = Join-Path $TestDrive "prepare-$code"
        $scripts = New-Item -ItemType Directory -Force "$lab/modules/tsw_windows_wsl"
        Copy-Item "$module/lab.ps1","$module/fixtures.ps1","$module/provision.ps1" $lab
        Move-Item "$lab/provision.ps1" $scripts.FullName
        Set-Content "$lab/setup_wsl.ps1" @'
param([switch]$PreviewLinux,[switch]$PrepareLinux,$Distro,$LinuxUser,$Repository)
if ($PreviewLinux) { Add-Content steps PreviewLinux }
if ($PrepareLinux) { Add-Content steps PrepareLinux }
exit 0
'@
        Set-Content "$scripts/provision_adapters.ps1" @'
function Get-TswGuestInventory {
    @{ExpectedPath='guest'; Target=@{Name='TSW-Ubuntu';Version=2;Id='one';Path='guest'}
      Record=@{Distro='TSW-Ubuntu';LinuxUser='tswoperator';Id='one';Revision='pin';Status='verified';UbuntuSha256='image'}}
}
'@
        Set-Content "$scripts/setup_adapters.ps1" @'
function Invoke-TswLinuxStage($probe,$revision) {
    Add-Content steps $probe.Mode
    return [int]$config.probe_exit
}
'@
        Set-Content "$lab/site.ps1" 'param($Step,$RunId,$Plan) Add-Content steps $Step; return @{ok=$true}'
        @{user='tswoperator';repository='/home/tswoperator/test';track='platform';guest_prerequisites='operator'
          candidate='pin';image_sha256='image';probe_exit=$code;hooks_sha256=(Get-FileHash "$lab/fixtures.ps1").Hash
          site_sha256=(Get-FileHash "$lab/site.ps1").Hash} | ConvertTo-Json | Set-Content "$lab/plan.json"
        Push-Location $lab
        try {
            & "$PSHOME/pwsh.exe" -NoProfile -File ./lab.ps1 Act prepare ('a'*32) ./plan.json 2>$null
            $LASTEXITCODE | Should -Be $code
            (Get-Content steps) -join ',' | Should -Be $expected
        } finally { Pop-Location }
    }

    It 'rejects invalid prerequisite handoffs before staging' {
        $plan = Join-Path $TestDrive 'invalid.json'
        foreach ($case in @(@('platform',$true),@('platform','Operator'),@('upgrade','operator'))) {
            @{user='tswoperator';repository='/home/tswoperator/test';track=$case[0]
              guest_prerequisites=$case[1]} | ConvertTo-Json | Set-Content $plan
            { & "$module/fixtures.ps1" -Step stage-and-bind -RunId ('f'*32) -Plan $plan } |
                Should -Throw '*Unapproved prerequisite handoff*'
        }
    }

    It 'observes only the exact returned preparation checkpoint without entering WSL' {
        function wsl.exe { throw 'Unexpected guest invocation' }
        $dir = New-Item -ItemType Directory -Force "$TestDrive/modules/tsw_windows_wsl"
        Copy-Item "$module/provision.ps1","$module/checkpoint.ps1" $dir
        $id = [guid]::NewGuid().ToString('D')
        $plan = Join-Path $TestDrive 'profile.json'
        $cfg = @{user='tswoperator';repository='/home/tswoperator/test';candidate=('b'*40);image_sha256=('c'*64)}
        $cfg | ConvertTo-Json | Set-Content $plan
        @'
function Get-TswGuestRoot { $TestDrive }
function Get-TswGuestInventory {
    @{ExpectedPath='test';Target=@{Name='TSW-Ubuntu';Version=2;Id=$id;Path='test'}
      Record=@{Distro='TSW-Ubuntu';Id=$id;LinuxUser=$cfg.user;Status='verified'
               Revision=$cfg.candidate;UbuntuSha256=$cfg.image_sha256}}
}
'@ | Set-Content "$dir/provision_adapters.ps1"
        . "$module/checkpoint.ps1"
        $binding = @{Distro='TSW-Ubuntu';LinuxUser=$cfg.user;Repository=$cfg.repository}
        $proof = Get-TswCheckpointRecord $binding $cfg.candidate $id 'prepare'
        Push-Location $TestDrive
        try {
            foreach ($case in 'started','returned','wrong-registration','wrong-revision') {
                if ($case -eq 'returned') { $proof.Phase = 'returned' }
                $proof.Registration = if ($case -eq 'wrong-registration') { [guid]::NewGuid().ToString('D') } else { $id }
                if ($case -eq 'wrong-revision') { $proof.Revision = 'd'*40 }
                $proof | ConvertTo-Json -Compress | Set-Content 'TSW-Ubuntu.prepare.json' -NoNewline
                $facts = & "$module/fixtures.ps1" -Step observe-prepare -RunId ('a'*32) -Plan $plan
                $facts.prepared | Should -Be ($case -eq 'returned')
                $facts.intervention | Should -BeFalse
            }
        } finally { Pop-Location }
    }

    It 'rejects unapproved guest runtime setup before invoking WSL' {
        function wsl.exe { throw 'Unexpected guest invocation' }
        Copy-Item "$module/fixtures.ps1" $TestDrive
        Set-Content "$TestDrive/stage_workspace.ps1" '$global:LASTEXITCODE = 0'
        $plan = Join-Path $TestDrive 'guest.json'
        Push-Location $TestDrive
        try {
            $null = New-Item -ItemType Directory -Force -Path 'modules/tsw_windows_wsl'
            Copy-Item "$TestDrive/stage_workspace.ps1" 'modules/tsw_windows_wsl'
            foreach ($value in @('true', $false, 1)) {
                @{user='tswoperator';repository='/home/tswoperator/test';track='platform'
                  install_access_runtime=$value} | ConvertTo-Json | Set-Content -LiteralPath $plan
                { & "$TestDrive/fixtures.ps1" -Step stage-and-bind -RunId ('e' * 32) -Plan $plan } |
                    Should -Throw '*Missing platform access runtime approval*'
            }
        } finally { Pop-Location }
    }

    It 'parses the complete acceptance bridge without executing it' {
        foreach ($script in 'lab.ps1','fixtures.ps1','site.ps1','resume_acceptance.ps1','acceptance_preflight.ps1','acceptance_update.ps1') {
            $tokens = $null
            $errors = $null
            $null = [Management.Automation.Language.Parser]::ParseFile(
                (Join-Path $module $script), [ref]$tokens, [ref]$errors)
            @($errors).Count | Should -Be 0
        }
    }

    It 'checks the original exclusive socket through refusal and releases it afterwards' {
        $held = [Collections.Generic.List[object]]::new()
        function pwsh.exe { '{"Checks":[{"Check":"Ingress","Status":"warning"}]}' }
        function python.exe {
            $held.Add($socket.SafeHandle)
            @{run=$args[6];step=$args[4];candidate='fixture';management='policy';profile='clean'
              kind='windows-live';facts=@{refused=$true}} | ConvertTo-Json | Set-Content -LiteralPath $args[10]
            $global:LASTEXITCODE = 0
        }
        # Exercise the real listener on an ephemeral port, never the host's HTTPS port.
        (Get-Content "$module/site.ps1" -Raw).Replace('::Loopback,443)', '::Loopback,0)') |
            Set-Content "$TestDrive/site.ps1"
        $run = 'd' * 32
        $null = New-Item -ItemType Directory -Path (Join-Path $TestDrive $run)
        $plan = Join-Path $TestDrive 'profile.json'
        @{candidate='fixture';management='policy';profile='clean'} | ConvertTo-Json | Set-Content $plan
        $reply = & "$TestDrive/site.ps1" -Step act-conflict -RunId $run -Plan $plan
        $reply.ok | Should -BeTrue
        $held.Count | Should -Be 1
        $held[0].IsClosed | Should -BeTrue
    }

    It 'keeps noisy child output out of action and observation records' {
        $display = [Collections.Generic.List[string]]::new()
        function Out-Host { process { $display.Add($_) } }
        function python.exe {
            $stepName = $args[4]
            $id = $args[6]
            $destination = $args[10]
            Write-Output 'child progress'
            @{run=$id;step=$stepName;candidate='fixture';management='policy';profile='clean';kind='windows-live'
              facts=@{ok=$true}} | ConvertTo-Json | Set-Content -LiteralPath $destination
            $global:LASTEXITCODE = 0
        }
        Copy-Item "$module/site.ps1" $TestDrive
        $run = 'b' * 32
        $null = New-Item -ItemType Directory -Path (Join-Path $TestDrive $run)
        $plan = Join-Path $TestDrive 'profile.json'
        @{candidate='fixture';management='policy';profile='clean'} | ConvertTo-Json | Set-Content -LiteralPath $plan
        foreach ($step in 'act-session','observe-resume') {
            $reply = & "$TestDrive/site.ps1" -Step $step -RunId $run -Plan $plan
            ($reply -is [hashtable]) | Should -BeTrue
            $reply.ok | Should -BeTrue
        }
        $display.Count | Should -Be 1
        $display[0] | Should -BeExactly 'child progress'
    }

    It 'preserves blocked and failed child exits even with progress' {
        function Out-Host { process {} }
        function python.exe {
            Write-Output 'child progress'
            $global:LASTEXITCODE = if ($args[4] -ceq 'act-session') { 2 } else { 1 }
        }
        Copy-Item "$module/site.ps1" $TestDrive
        $plan = Join-Path $TestDrive 'profile.json'
        '{}' | Set-Content -LiteralPath $plan
        { & "$TestDrive/site.ps1" -Step act-session -RunId ('c' * 32) -Plan $plan } |
            Should -Throw '*WSL12_BLOCKED*'
        { & "$TestDrive/site.ps1" -Step observe-resume -RunId ('c' * 32) -Plan $plan } |
            Should -Throw '*Scenario unavailable*'
        $global:LASTEXITCODE = 0
    }

    It 'returns blocked before attempting a host reservation for an unsupported upgrade' {
        $lab = New-Item -ItemType Directory -Path "$TestDrive/controller/modules/wsl" -Force
        foreach ($file in 'resume_acceptance.ps1','acceptance_update.ps1','acceptance_preflight.ps1') {
            Copy-Item "$module/$file" $lab.FullName
        }
        $management = Join-Path $TestDrive ('tsw-management-' + ('e'*40))
        $policy = New-Item -ItemType Directory -Path "$management/modules/tsw_windows_wsl" -Force
        Copy-Item "$module/setup_plan.ps1","$module/diagnostics.ps1" $policy.FullName
        $configDir = New-Item -ItemType Directory -Path "$management/modules/tsw_core/infra/config" -Force
        $asset = Join-Path $configDir.FullName product-releases.json
        Copy-Item "$module/../tsw_core/infra/config/product-releases.json" $asset
        $codeDir = New-Item -ItemType Directory -Path "$management/modules/tsw_core/src" -Force
        $grants = Join-Path $codeDir.FullName product-successors.json
        Copy-Item "$module/../tsw_core/src/product-successors.json" $grants
        @'
param($Distro,$LinuxUser,$Repository,$InstallationRepository,$SourceRevision,$TargetRevision,
      [switch]$Update,[switch]$ApproveRelayInspection,[switch]$ApplyUpdate,[switch]$RecoverUpdate)
if ($Update -and $ApproveRelayInspection -and $ApplyUpdate -and $RecoverUpdate -and
    $Repository -ceq '/home/tswoperator/management' -and $InstallationRepository -ceq '/home/tswoperator/two' -and
    $TargetRevision -ceq ('d'*40) -and $SourceRevision -ceq '1780746861b9e09ed3abf4717ee63229a1819a15') { exit 0 }
exit 9
'@ | Set-Content "$management/setup_wsl.ps1"
        @'
function Get-TswWindowsRevision { if ($args.Count) { 'e' * 40 } else { 'd' * 40 } }
function python.exe { $global:LASTEXITCODE = 0 }
function New-ScheduledTaskAction { throw 'Unexpected task action' }
function Register-ScheduledTask { throw 'Unexpected registration' }
'@ | Set-Content "$lab/setup_adapters.ps1"
        $plan = Join-Path $TestDrive 'denied.json'
        $config = @{user='tswoperator';repository='/home/tswoperator/controller'
          fixture=@{creation=('b'*64)}
          source='1780746861b9e09ed3abf4717ee63229a1819a15';candidate=('d'*40)
          management=('e'*40);management_repository='/home/tswoperator/management';upgrades=@{}}
        foreach ($name in 'upgrade','recover_upgrade') {
            $path = if ($name -eq 'upgrade') { '/home/tswoperator/one' } else { '/home/tswoperator/two' }
            $config.upgrades[$name] = @{installation=$path;active="$path/.tiny-swarm-world/product/active/code"
                journal="$path/.tiny-swarm-world/installation/product-upgrade.json"}
        }
        $config | ConvertTo-Json -Depth 4 | Set-Content $plan
        $hash = (Get-FileHash $plan).Hash
        & "$PSHOME/pwsh.exe" -NoProfile -NonInteractive -File "$lab/resume_acceptance.ps1" -Plan $plan -Approval $hash 2>$null
        $LASTEXITCODE | Should -Be 2
        $arguments = @('-NoProfile','-NonInteractive','-File',"$lab/acceptance_update.ps1",
            '-Plan',$plan,'-Approval',$hash,'-RunId',('f'*32),'-Scenario','recover_upgrade','-ApplyUpdate','-RecoverUpdate')
        & "$PSHOME/pwsh.exe" @arguments
        $LASTEXITCODE | Should -Be 3
        $entry = @{tag='beta-fixture'; revision=('d'*40); package_version='0.6.3'
                   dependency_lock=('sha256:' + 'a'*64); readers=@(1,2); wsl2='execute'; windows='preview'}
        $publication = @{schema_version=2; wsl_successors=@($entry)}
        $publication | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $grants -Encoding utf8NoBOM
        & "$PSHOME/pwsh.exe" @arguments
        $LASTEXITCODE | Should -Be 3
        $entry.windows = 'execute'
        $publication | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $grants -Encoding utf8NoBOM
        @'
function Test-TswRunningGuest { $true }
function New-TswSetupAdapters {
    @{ UpdateSnapshot = { @{ Snapshot=('A'*64); Correlation=('b'*64); Services=('c'*64) } } }
}
'@ | Set-Content "$policy/setup_adapters.ps1"
        $null = New-Item -ItemType Directory -Path (Join-Path $TestDrive ('f'*32))
        $inspect = $arguments[0..($arguments.Count-3)]
        & "$PSHOME/pwsh.exe" @arguments
        $LASTEXITCODE | Should -Be 3
        & "$PSHOME/pwsh.exe" @inspect -SessionCheck bind
        $LASTEXITCODE | Should -Be 0
        & "$PSHOME/pwsh.exe" @inspect -SessionCheck bind
        $LASTEXITCODE | Should -Be 3
        & "$PSHOME/pwsh.exe" @arguments
        $LASTEXITCODE | Should -Be 0
        $adapter = Get-Content -Raw "$policy/setup_adapters.ps1"
        foreach ($drift in @(
            $adapter.Replace("'A'*64","'D'*64"),
            $adapter.Replace("'b'*64","'d'*64"),
            $adapter.Replace("'c'*64","'d'*64"),
            $adapter.Replace('$true','$false')
        )) {
            Set-Content "$policy/setup_adapters.ps1" $drift
            & "$PSHOME/pwsh.exe" @arguments
            $LASTEXITCODE | Should -Be 3
        }
        Set-Content "$policy/setup_adapters.ps1" $adapter
        $config.track = 'upgrade'
        $config.fixture = @{guest=('a'*64)}
        $config | ConvertTo-Json -Depth 4 | Set-Content $plan
        $inspectArgs = @('-NoProfile','-NonInteractive','-File',"$lab/resume_acceptance.ps1",
            '-Plan',$plan,'-Approval',(Get-FileHash $plan).Hash,'-InspectSource')
        Copy-Item "$module/provision.ps1" $lab.FullName
        @'
function Get-TswGuestInventory {
    @{Target=@{Name='TSW-Ubuntu';Version=2;Id='owned';Path='dedicated'}; ExpectedPath='dedicated'
      Record=@{Distro='TSW-Ubuntu';LinuxUser='tswoperator';Id='owned';Status='verified';Revision=('d'*40)}}
}
'@ | Set-Content "$lab/provision_adapters.ps1"
        @'
function Get-ScheduledTask {}
function python.exe {
    $global:LASTEXITCODE = 0
    if ($args[-1] -eq 'observe') {
        @{guest=('a'*64);creation=('b'*64);manager=('c'*64);worker1=('d'*64);worker2=('e'*64)
          installation=('f'*64)} | ConvertTo-Json -Compress
    }
}
function New-TswBundleDirectory { New-Item -ItemType Directory -Path "$PSScriptRoot/private" }
'@ | Add-Content "$lab/setup_adapters.ps1"
        Set-Content "$policy/setup_adapters.ps1" $adapter.Replace("'b'*64","'a'*64")
        & "$PSHOME/pwsh.exe" @inspectArgs 2>$null
        $LASTEXITCODE | Should -Be 2
        Test-Path "$lab/private" | Should -BeFalse
        Set-Content "$policy/setup_adapters.ps1" $adapter
        $result = & "$PSHOME/pwsh.exe" @inspectArgs
        $LASTEXITCODE | Should -Be 0
        $result | Should -BeExactly 'private'
        (Get-Content -Raw "$lab/private/fixture.json" | ConvertFrom-Json -AsHashtable).Count | Should -Be 6
        & "$PSHOME/pwsh.exe" @inspectArgs -Remove 2>$null
        $LASTEXITCODE | Should -Be 2
        Add-Content $plan ' '
        & "$PSHOME/pwsh.exe" @arguments
        $LASTEXITCODE | Should -Be 3
        $global:LASTEXITCODE = 0
    }

    It 'requires the running recovery task for the exact installation' {
        . "$module/successor_session.ps1"
        function Get-TswReviewedSuccessorPlan($Plan) { $Plan }
        function Get-TswSessionOwnerSid { 'fixture-owner' }
        function Assert-TswSuccessorHelper {}
        function Assert-TswPhysicalSessionDirectory {}
        function Assert-TswSessionRegistration {}
        function Get-TswSessionTarget { $fixtureLink }
        $id = [guid]::NewGuid().ToString()
        $guest = [pscustomobject]@{DistributionName='TSW-Ubuntu';PSChildName=$id}
        $plan = @{Distro='TSW-Ubuntu';LinuxUser='tswoperator';Repository='/home/tswoperator/management'
            InstallationRepository='/home/tswoperator/one'}
        $fixtureLink = @{LinuxUser=$plan.LinuxUser;InstallationRepository=$plan.InstallationRepository
            Repository='/home/tswoperator/helper';Registration=$id;Services=('c'*64)
            Revision='46071658a0773693b9205290183a2d02e144d55a'}
        $digest = 'A'*64
        $helper = "$env:USERPROFILE\fixture\modules\tsw_windows_wsl"
        $action = @{Execute=(Join-Path $PSHOME 'pwsh.exe')
            Arguments=('-NoProfile -NonInteractive -File "{0}/session_start.ps1" -Distro TSW-Ubuntu -Digest {1} -ApproveRootObservations -Linked -ApproveServiceRecovery' -f $helper,$digest)}
        $task = @{State='Running';Actions=@($action);TaskName='TinySwarmWorld-Session-TSW-Ubuntu'
            Description="Tiny Swarm World WSL session v1 fixture-owner TSW-Ubuntu recovery-nodes $digest"}
        { Get-TswSuccessorLink $plan $task @($guest) 'TSW-Ubuntu' } | Should -Not -Throw
        $plan.InstallationRepository = '/home/tswoperator/two'
        { Get-TswSuccessorLink $plan $task @($guest) 'TSW-Ubuntu' } | Should -Throw '*does not match*'
        $plan.InstallationRepository = $fixtureLink.InstallationRepository
        $task.State = 'Ready'
        { Get-TswSuccessorLink $plan $task @($guest) 'TSW-Ubuntu' } | Should -Throw '*linked recovery*'
        $task.State = 'Running'
        $task.Description = $task.Description.Replace('recovery-nodes','observed-nodes')
        { Get-TswSuccessorLink $plan $task @($guest) 'TSW-Ubuntu' } | Should -Throw '*linked recovery*'
    }

    It 'admits only executable, disjoint upgrade fixtures on the reviewed candidate' {
        function New-TestInstallation([string]$Path) {
            @{installation=$Path; active="$Path/.tiny-swarm-world/product/active/code"
              journal="$Path/.tiny-swarm-world/installation/product-upgrade.json"}
        }
        $config = @{user='tswoperator';repository='/home/tswoperator/controller'
            management_repository='/home/tswoperator/management'
            source='1780746861b9e09ed3abf4717ee63229a1819a15';candidate=('d'*40)
            upgrades=@{upgrade=(New-TestInstallation '/home/tswoperator/one')
                       recover_upgrade=(New-TestInstallation '/home/tswoperator/two')}}
        { Assert-TswAcceptanceUpgrade $config ('e'*40) } | Should -Throw '*mismatch*'
        Mock Get-TswSuccessorPreviewPins { 'd'*40 }
        { Assert-TswAcceptanceUpgrade $config $config.candidate } | Should -Throw '*executable*'
        Mock Get-TswSuccessorExecutionPins { 'd'*40 }
        { Assert-TswAcceptanceUpgrade $config $config.candidate } | Should -Not -Throw
        $config.upgrades.upgrade.active = '/home/tswoperator/other'
        { Assert-TswAcceptanceUpgrade $config $config.candidate } | Should -Throw '*evidence*'
        foreach ($path in '/home/tswoperator/two','/home/tswoperator/two/nested','/home/tswoperator/controller/src',
                          '/home/tswoperator/management/src') {
            $config.upgrades.upgrade = New-TestInstallation $path
            { Assert-TswAcceptanceUpgrade $config $config.candidate } | Should -Throw '*overlap*'
        }
    }

    It 'discovers the packaged entry point without invoking Windows setup' {
        Push-Location $root
        try {
            $manifest = python.exe -B -m modules.tsw_windows_wsl.scenario_suite --list | ConvertFrom-Json
            $LASTEXITCODE | Should -Be 0
            $manifest.scenarios.Count | Should -Be 16
            $manifest.steps.'act-session' | Should -BeExactly 'resume'
            $manifest.steps.'act-recover_upgrade' | Should -BeExactly 'recover_upgrade'
            $manifest.steps.'observe-cleanup' | Should -BeExactly 'cleanup'
        } finally { Pop-Location }
    }

    It 'refuses a replay before dispatching the child process' {
        $run = 'a' * 32
        Copy-Item "$module/site.ps1" $TestDrive
        $dir = New-Item -ItemType Directory -Path (Join-Path $TestDrive $run)
        Set-Content -LiteralPath (Join-Path $dir.FullName 'act-fault.json') -Value '{}'
        $plan = Join-Path $TestDrive 'profile.json'
        Set-Content -LiteralPath $plan -Value '{}'
        { & "$TestDrive/site.ps1" -Step act-fault -RunId $run -Plan $plan } |
            Should -Throw '*Repeated step*'
    }
}
