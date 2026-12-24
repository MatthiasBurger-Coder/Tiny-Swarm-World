BeforeAll {
    $module = (Resolve-Path "$PSScriptRoot/..").Path
    $root = (Resolve-Path "$module/../..").Path
}

Describe 'WSL-12 technical gate without a live runner' {
    It 'parses the complete acceptance bridge without executing it' {
        foreach ($script in 'lab.ps1','fixtures.ps1','site.ps1','resume_acceptance.ps1') {
            $tokens = $null
            $errors = $null
            $null = [Management.Automation.Language.Parser]::ParseFile(
                (Join-Path $module $script), [ref]$tokens, [ref]$errors)
            @($errors).Count | Should -Be 0
        }
    }

    It 'discovers the packaged entry point without invoking Windows setup' {
        Push-Location $root
        try {
            $manifest = python.exe -B -m modules.tsw_windows_wsl.scenario_suite --list | ConvertFrom-Json
            $LASTEXITCODE | Should -Be 0
            $manifest.scenarios.Count | Should -Be 15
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
