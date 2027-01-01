BeforeAll {
    foreach ($name in 'checkpoint','session_registration','setup_plan','setup_adapters','provision',
        'successor_session','simple_update') {
        . "$PSScriptRoot/../$name.ps1"
    }
}

Describe 'Simple updates from an existing Windows owner session' {
    BeforeEach {
        $fixture = @{
            Distro='TSW-Ubuntu'; LinuxUser='tswoperator'; Revision=('b'*40)
            Registration=([guid]::NewGuid().ToString('D')); Repository='/home/tswoperator/application'
        }
        $receiptPath = Join-Path $TestDrive 'TSW-Ubuntu.install.json'
        $history = [Collections.Generic.List[object]]::new()
        $fake = @{
            StateRoot = { $TestDrive }
            Revision = { 'd'*40 }
            Inventory = {
                @{
                    ExpectedPath='path'
                    Target=@{ Name=$fixture.Distro; Id=$fixture.Registration; Path='path'; Version=2 }
                    Record=@{ Distro=$fixture.Distro; LinuxUser=$fixture.LinuxUser; Revision=$fixture.Revision
                        Id=$fixture.Registration; Status='verified' }
                }
            }
            Running = { $true }
            Registration = { $fixture.Registration }
            Linux = { param($guest,$pin) $history.Add($guest); 0 }
            UpdateSnapshot = { 'A'*64 }
            Verify = { $true }
        }
        $saveReceipt = {
            $record = Get-TswCheckpointRecord $fixture $fixture.Revision $fixture.Registration install
            $record.Phase = 'returned'
            [IO.File]::WriteAllText($receiptPath, ($record | ConvertTo-Json -Compress))
        }
        & $saveReceipt
    }

    It 'forwards exact JSON arguments without waking the guest or inspecting privileged files' {
        $fake.UpdateSnapshot = { throw 'Unexpected privileged inspection' }
        $fake.Verify = { throw 'Unexpected bridge action' }
        $result = Invoke-TswSimpleUpdate @('update','--check','--json') $fake
        $result.Code | Should -Be 0
        $result.Message | Should -BeNullOrEmpty
        $history.Count | Should -Be 1
        $guest = $history[0]
        $guest.InstallationRepository | Should -BeExactly $fixture.Repository
        $guest.Repository | Should -BeExactly ('/home/tswoperator/tsw-management-' + ('d'*40))
        $argv = Get-TswGuestArguments $guest ('d'*40) SimpleUpdate '-'
        ($argv -join ' ') | Should -Not -Match $fixture.Registration
        $argv[0..3] | Should -Be @('--distribution','TSW-Ubuntu','--user','tswoperator')
        $argv[-4..-1] | Should -Be @('none','update','--check','--json')
    }

    It 'refuses a stopped guest, ambiguous registration, mismatched owner and incomplete receipt' {
        foreach ($override in @(
            @{ Running={ $false } },
            @{ Registration={ throw 'Ambiguous' } },
            @{ Registration={ [guid]::NewGuid().ToString('D') } },
            @{ Inventory={ @{Target=$null; Record=$null} } }
        )) {
            $copy = $fake.Clone()
            foreach ($key in $override.Keys) { $copy[$key] = $override[$key] }
            (Invoke-TswSimpleUpdate @('update','--check') $copy).Code | Should -Be 1
        }
        [IO.File]::WriteAllText($receiptPath, [IO.File]::ReadAllText($receiptPath).Replace('returned','started'))
        (Invoke-TswSimpleUpdate @('update','--check') $fake).Code | Should -Be 1
        $history.Count | Should -Be 0
    }

    It 'rejects malformed or contradictory options before any target lookup' {
        $fake.Inventory = { throw 'Must not inspect' }
        foreach ($line in 'update --check --live','update --all --to next','update jenkins --all',
            'update --approve-live','update --live --preview','update --check --json --json',
            'update --check --approve-relay-inspection','update --to','update unsafe;input','update --app') {
            (Invoke-TswSimpleUpdate ($line.Split(' ')) $fake).Code | Should -Be 2
        }
        $history.Count | Should -Be 0
    }

    It 'keeps live consent separate from the relay grant and pins the historical recovery' {
        $legacy = (Read-TswReleasePolicy).Historical
        $fixture.Revision = $legacy.source_revision
        & $saveReceipt
        $result = Invoke-TswSimpleUpdate @('update','--live','--recover','--approve-relay-inspection') $fake
        $result.Code | Should -Be 0
        $history[0].TargetRevision | Should -BeExactly $legacy.target_revision
        $history[0].SimpleArguments | Should -Be @('update','--live','--recover')
        $history[0].ApproveRelayInspection | Should -BeTrue
        (Invoke-TswSimpleUpdate @('update','--to','latest','--approve-relay-inspection') $fake).Code | Should -Be 1
        $history.Count | Should -Be 1
    }

    It 'preserves a guest partial failure and refuses ownership drift after dispatch' {
        $fake.Linux = { param($guest) $history.Add($guest); 3 }
        (Invoke-TswSimpleUpdate @('update','jenkins','--preview') $fake).Code | Should -Be 3
        $fake.Linux = { param($guest) $history.Add($guest); $fixture.Registration = [guid]::NewGuid().ToString('D'); 0 }
        $result = Invoke-TswSimpleUpdate @('update','--all','--live','--approve-live','--approve-relay-inspection') $fake
        $result.Code | Should -Be 1
        $result.Message | Should -Match 'journal'
        $history[1].SimpleArguments | Should -Be @('update','--all','--live','--approve-live')
    }
}
