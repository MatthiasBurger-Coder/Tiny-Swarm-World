. "$PSScriptRoot/stdio.ps1"

function Get-TswWindowsRevision([string]$Root = "$PSScriptRoot/../..") {
    if (!$IsWindows) { throw 'Windows required' }
    $root = (Get-Item -LiteralPath $Root).FullName
    $gitArgs = @('--no-optional-locks', '-C', $root)
    $top = & git.exe @gitArgs rev-parse --show-toplevel 2>$null
    if ($LASTEXITCODE -or !$top -or [IO.Path]::GetFullPath($top) -ne $root) { throw 'Wrong checkout' }
    $head = & git.exe @gitArgs rev-parse --verify HEAD 2>$null
    if ($LASTEXITCODE) { throw 'Unknown revision' }
    $dirty = & git.exe @gitArgs status --porcelain --untracked-files=normal 2>$null
    if ($LASTEXITCODE -or $dirty) { throw 'Unreviewed checkout' }
    return $head
}

function Get-TswWorkspaceArguments($Target, $Revision, $Minimum, $Bundle, $Digest) {
    if ($Digest -cnotmatch '^[a-f0-9]{64}\z') { throw 'Invalid workspace bundle digest' }
    return @('--distribution', $Target.Distro, '--user', $Target.LinuxUser, '--cd', '/',
        '--exec', '/usr/bin/python3', '-I', '-S', '-B', '-', $Target.Distro, $Target.LinuxUser,
        $Target.Repository, $Revision, [string]$Minimum, $Bundle, $Digest)
}

function New-TswBundleDirectory {
    $owner = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetAccessRuleProtection($true, $false)
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        $owner, 'FullControl', 'ContainerInherit, ObjectInherit', 'None', 'Allow'))
    $name = 'tsw-stage-' + [guid]::NewGuid().ToString('N')
    $directory = [IO.DirectoryInfo]::new((Join-Path $env:LOCALAPPDATA $name))
    if ($directory.Exists) { throw 'Temporary directory collision' }
    [void][IO.FileSystemAclExtensions]::Create($directory, $acl)
    return $directory
}

function Export-TswWorkspaceBundle($Bundle, $Revision) {
    $root = (Get-Item -LiteralPath "$PSScriptRoot/../..").FullName
    $start = [Diagnostics.ProcessStartInfo]::new('git.exe')
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.Environment['GIT_TERMINAL_PROMPT'] = '0'
    foreach ($arg in @('--no-optional-locks', '-C', $root, 'bundle', 'create', '-q', '-', 'HEAD')) {
        $start.ArgumentList.Add($arg)
    }
    $process = [Diagnostics.Process]::Start($start)
    try {
        $timer = [Diagnostics.Stopwatch]::StartNew()
        $stderr = $process.StandardError.ReadToEndAsync()
        $stream = $process.StandardOutput.BaseStream
        $buffer = [byte[]]::new(1MB)
        $file = [IO.File]::Open($Bundle, 'CreateNew', 'Write', 'None')
        try {
            while ($true) {
                $read = $stream.ReadAsync($buffer, 0, $buffer.Length)
                $remaining = 300000 - $timer.ElapsedMilliseconds
                if ($remaining -le 0 -or !$read.Wait([int]$remaining)) { throw 'Git bundle timed out' }
                if (!$read.Result) { break }
                if ($file.Length + $read.Result -gt 1GB) { throw 'Git bundle exceeds 1 GiB' }
                $file.Write($buffer, 0, $read.Result)
            }
        } finally { $file.Dispose() }
        $remaining = 300000 - $timer.ElapsedMilliseconds
        if ($remaining -le 0 -or !$process.WaitForExit([int]$remaining) -or $process.ExitCode -ne 0 -or
            $stderr.Result.Length -or (Get-TswWindowsRevision) -cne $Revision) {
            throw 'Cannot export clean pinned Git bundle'
        }
    } finally {
        if (!$process.HasExited) { $process.Kill($true) }
        $process.Dispose()
    }
    return (Get-FileHash -LiteralPath $Bundle -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Test-TswRunningGuest($Target) {
    $names = & "$env:SystemRoot/System32/wsl.exe" --list --running --quiet 2>$null
    if ($LASTEXITCODE) { return $false }
    return @($names | ForEach-Object { ($_ -replace '\x00', '').Trim() }) -ccontains $Target.Distro
}

function Test-TswVerificationEvent([string]$Line, [string]$ExpectedId) {
    $document = $null
    try {
        # PowerShell member enumeration can make a single-item array look like an event.
        $document = [System.Text.Json.JsonDocument]::Parse($Line)
        $root = $document.RootElement
        if ($root.ValueKind -ne [System.Text.Json.JsonValueKind]::Object) { return $false }
        $record = [hashtable]::new([StringComparer]::Ordinal)
        foreach ($field in $root.EnumerateObject()) {
            if ($record.ContainsKey($field.Name) -or
                $field.Value.ValueKind -ne [System.Text.Json.JsonValueKind]::String) { return $false }
            $record.Add($field.Name, $field.Value.GetString())
        }
        return $record.Count -eq 5 -and $record.check_id -cmatch '^[a-f0-9]{32}\z' -and
            (!$ExpectedId -or $record.check_id -ceq $ExpectedId) -and
            $record.operation -ceq 'verify' -and $record.environment -ceq 'wsl2' -and
            $record.status -ceq 'SUCCESS' -and $record.reason -ceq 'bridge_verified'
    } catch {
        return $false
    } finally {
        if ($null -ne $document) { $document.Dispose() }
    }
}

function Invoke-TswGuestProcess(
    [string[]]$Arguments,
    [string]$Executable = "$env:SystemRoot/System32/wsl.exe",
    [ValidateRange(1,120000)][int]$TimeoutMs = 120000
) {
    $start = [Diagnostics.ProcessStartInfo]::new($Executable)
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    foreach ($argument in $Arguments) { $start.ArgumentList.Add($argument) }

    $process = [Diagnostics.Process]::Start($start)
    try {
        # Drain both pipes concurrently. The Python verifier emits one event on stderr.
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        $tasks = [Threading.Tasks.Task[]]@($stdout, $stderr, $process.WaitForExitAsync())
        if (![Threading.Tasks.Task]::WaitAll($tasks, $TimeoutMs)) {
            if (!$process.HasExited) { $process.Kill() }
            throw 'Guest verification timed out'
        }
        if ($process.ExitCode -ne 0 -or $stdout.Result.Length -ne 0 -or
            $stderr.Result -cnotmatch '\A[^\r\n]+(?:\r?\n)?\z') {
            throw 'Guest verification failed'
        }
        return $stderr.Result.TrimEnd([char[]]"`r`n")
    } finally {
        $process.Dispose()
    }
}

function Get-TswGuestArguments($Target, $Revision, $Action, $CheckId) {
    if ($Action -cin 'SessionNodes','LinkedSessionNodes','RecoverServices','VerifyServices' -and
        ($Target['ApproveRootObservations'] -isnot [bool] -or !$Target['ApproveRootObservations'])) {
        throw 'Session observations require explicit approval'
    }
    if ($Action -cin 'LinkedSessionNodes','RecoverServices','VerifyServices' -and
        (!$Target['InstallationRepository'] -or $Target['Correlation'] -cnotmatch '^[a-f0-9]{64}\z')) {
        throw 'Missing session link evidence'
    }
    if ($Action -cin 'RecoverServices','VerifyServices' -and
        ($Target['ApproveServiceRecovery'] -isnot [bool] -or !$Target['ApproveServiceRecovery'] -or
         $Target['Services'] -cnotmatch '^[a-f0-9]{64}\z' -or
         $Target['Logon'] -cnotmatch '^[1-9][0-9]*-[1-9][0-9]*\z')) {
        throw 'Missing service recovery approval or identity'
    }
    if ($Action -ceq 'SessionNodes' -and
        ($Target.ContainsKey('InstallationRepository') -or $Target.ContainsKey('Correlation'))) {
        throw 'Unexpected session link evidence'
    }
    # Keep identity, checkout and host checks in one guest invocation.
    $probe = @'
set -eu
test "$WSL_DISTRO_NAME" = "$1"
test "$(/usr/bin/id -un)" = "$2"
uid=$(/usr/bin/id -u)
test "$uid" -gt 0
test "$(pwd -P)" = "$3"
test "$(/usr/bin/findmnt -n -o FSTYPE -T .)" = ext4
test "$(/usr/bin/git rev-parse --show-toplevel)" = "$3"
test "$(/usr/bin/git rev-parse --verify HEAD)" = "$4"
dirty=$(/usr/bin/git --no-optional-locks status --porcelain --untracked-files=normal)
test -z "$dirty"
unset TSW_INFRA_ROOT PYTHONHOME TSW_NATIVE_LINUX_VENV
export PYTHONPATH=. PYTHONNOUSERSITE=1
export TSW_HOST_BINDINGS_PATH="$PWD/.tiny-swarm-world/wsl-host-binding/host-bindings.json"
export TSW_REPOSITORY_ROOT="$PWD"
export TSW_LXC_PROXY_LISTEN_ADDRESS=127.0.0.1
if [ "$5" = PreviewLinux ] || [ "$5" = PrepareLinux ] || [ "$5" = GuestPrerequisites ] || [ "$5" = Bind ]; then
    exec /usr/bin/python3 -B -S -m modules.tsw_windows_wsl.stages "$5" "$4"
fi
python=.tiny-swarm-world/install-venv/bin/python
if [ "$5" = Diagnose ]; then
    exec "$python" -B -m modules.tsw_windows_wsl.diagnostics "$4" "$6"
fi
if [ "$5" = SimpleUpdate ]; then
    export TSW_WSL_MANAGEMENT_REVISION="$4"
    shift 6
    exec "$python" -B -m modules.tsw_windows_wsl.simple_update "$@"
fi
if [ "$5" = Update ]; then
    export TSW_WSL_MANAGEMENT_REVISION="$4"
    shift 6
    exec "$python" -B -m modules.tsw_windows_wsl.update "$@"
fi
if [ "$5" = SessionInventory ]; then
    test "$#" = 6
    exec "$python" -B -m modules.tsw_windows_wsl.session_inventory "$4" "$6"
fi
if [ "$5" = LinkServices ]; then
    test "$#" = 7
    exec "$python" -B -m modules.tsw_windows_wsl.session_link "$4" "$1" "$7" --include-services
fi
if [ "$5" = RecoverServices ] || [ "$5" = VerifyServices ]; then
    test "$#" = 10
    mode=--check-services
    if [ "$5" = RecoverServices ]; then mode=--approve-service-recovery; fi
    exec "$python" -B -m modules.tsw_windows_wsl.session_nodes "$4" "$1" --approve-session-start --approve-root-observations "$7" "$8" "$mode" "$9" "${10}"
fi
if [ "$5" = LinkSession ]; then
    test "$#" = 7
    exec "$python" -B -m modules.tsw_windows_wsl.session_link "$4" "$1" "$7"
fi
if [ "$5" = LinkedSessionNodes ]; then
    test "$#" = 8
    exec "$python" -B -m modules.tsw_windows_wsl.session_nodes "$4" "$1" --approve-session-start --approve-root-observations "$7" "$8"
fi
if [ "$5" = SessionNodes ]; then
    test "$#" = 6
    exec "$python" -B -m modules.tsw_windows_wsl.session_nodes "$4" "$1" --approve-session-start --approve-root-observations
fi
if [ "$5" != Check ]; then
    exec "$python" -B -m modules.tsw_windows_wsl.stages "$5" "$4"
fi
export TSW_WSL_CHECK_ID="$6"
exec "$python" -B -m modules.tsw_windows_wsl --check
'@
    if ($Target.ContainsKey('Registration') -and $Action -cne 'SimpleUpdate') {
        $registration = ([guid]$Target.Registration).ToString('D')
        $probe = "export TSW_WSL_REGISTRATION=$registration`n" + $probe
    }
    $wslArgs = @('--distribution', $Target.Distro, '--user', $Target.LinuxUser,
        '--cd', $Target.Repository, '--exec', '/bin/sh', '-c', ($probe -replace "`r", ''),
        'tsw-check', $Target.Distro, $Target.LinuxUser, $Target.Repository, $Revision, $Action, $CheckId)
    if ($Action -ceq 'SimpleUpdate') {
        $inspection = if ($Target['ApproveRelayInspection'] -is [bool] -and $Target.ApproveRelayInspection) {
            'approved'
        } else { 'none' }
        $wslArgs += @($Target.InstallationRepository, $Target.SourceRevision,
            ($Target['TargetRevision'] ?? '-'), ($Target['SessionCorrelation'] ?? '-'), $inspection)
        $wslArgs += $Target.SimpleArguments
    } elseif ($Action -ceq 'Update') {
        if ($Target.ApproveRelayInspection -isnot [bool] -or !$Target.ApproveRelayInspection) {
            throw 'Relay inspection requires approval'
        }
        $wslArgs += @($Target.InstallationRepository, $Target.SourceRevision, $Target.TargetRevision, '--inspect-relay')
        if ($Target['SuccessorPreview'] -or $Target['SuccessorExecution'] -or
            $Target.SourceRevision -ceq '1780746861b9e09ed3abf4717ee63229a1819a15') {
            $null = Get-TswReviewedSuccessorPlan $Target
            if ($Target['SessionCorrelation'] -isnot [string] -or $Target['SessionCorrelation'] -cnotmatch '^[a-f0-9]{64}\z') {
                throw 'Expected an attested successor session'
            }
            $wslArgs += @('--session-correlation', $Target.SessionCorrelation)
        }
        if ($Target.ApplyUpdate) { $wslArgs += '--apply' }
        if ($Target.RecoverUpdate) { $wslArgs += '--resume' }
        if ($Target.AdoptionManifest) { $wslArgs += @('--inventory', $Target.AdoptionManifest) }
        if ($Target['InfrastructureRoot']) { $wslArgs += @('--infrastructure', $Target.InfrastructureRoot) }
    } elseif ($Action -cin 'LinkSession','LinkServices') {
        $wslArgs += $Target.InstallationRepository
    } elseif ($Action -cin 'RecoverServices','VerifyServices') {
        $wslArgs += @($Target.InstallationRepository, $Target.Correlation, $Target.Services, $Target.Logon)
    } elseif ($Action -ceq 'LinkedSessionNodes') {
        $wslArgs += @($Target.InstallationRepository, $Target.Correlation)
    }
    return $wslArgs
}

function Test-TswGuestCheckout($Target, $Revision) {
    $id = [guid]::NewGuid().ToString('N')
    $wslArgs = Get-TswGuestArguments $Target $Revision Check $id
    return Test-TswVerificationEvent (Invoke-TswGuestProcess -Arguments $wslArgs) $id
}

function Set-TswGuestEnvironment($Start, $Config) {
    if ($Config.version -ne 1 -or $Config.environment -isnot [Collections.IDictionary]) {
        throw 'Invalid WSL environment configuration'
    }
    $keys = @(
        'TSW_PORTAINER_STACK_REQUEST_TIMEOUT_SECONDS', 'TSW_DEPLOYMENT_VERIFY_TIMEOUT_SECONDS',
        'TSW_SETUP_WORKFLOW_TIMEOUT_SECONDS', 'TSW_SETUP_HEARTBEAT_INTERVAL_SECONDS',
        'TSW_SETUP_MAX_CONCURRENCY', 'TSW_WINDOWS_BRIDGE_TIMEOUT_SECONDS',
        'TSW_INFISICAL_READINESS_ATTEMPTS', 'TSW_INFISICAL_READINESS_INTERVAL_SECONDS',
        'TSW_LXC_DOCKER_REGISTRY_MIRROR', 'TSW_PULSAR_ADMIN_URL', 'TSW_PULSAR_PUBLIC_ADMIN_URL',
        'TSW_TRAEFIK_TLS_CERT_SECRET_NAME', 'TSW_TRAEFIK_TLS_KEY_SECRET_NAME', 'TSW_TRAEFIK_GUI_USERS_SECRET_NAME'
    )
    $forward = foreach ($key in $Config.environment.Keys) {
        if ($key -cnotin $keys) { throw 'Unsupported WSL environment key' }
        $value = $Start.Environment[$key] ?? $Config.environment[$key]
        if ($null -eq $value) { continue }
        if ($value -isnot [string] -or !$value.Trim() -or $value -match '[\x00-\x1f]' -or
            $value.Length -gt 2048 -or $value -match '://[^/]*@') {
            throw 'Invalid WSL environment value'
        }
        $Start.Environment[$key] = $value
        "$key/u"
    }
    # Only this child gets the allowlist. Do not copy ambient WSLENV entries.
    $Start.Environment['WSLENV'] = $forward -join ':'
}

function Invoke-TswLinuxStage($Target, $Revision) {
    # Inherit the console for Linux prompts. Never pipe credentials or capture installer output.
    $start = [Diagnostics.ProcessStartInfo]::new("$env:SystemRoot/System32/wsl.exe")
    $start.UseShellExecute = $false
    if ($Target.Mode -cin 'Bind','PrepareLinux','PreviewLinux','Install','Repair','Resume','ValidateConfiguration','GuestPrerequisites') {
        $config = Get-Content -LiteralPath "$PSScriptRoot/wsl.config.json" -Raw | ConvertFrom-Json -AsHashtable
        Set-TswGuestEnvironment $start $config
    }
    $action = $Target.Mode
    if ($action -ceq 'SimpleUpdate') {
        $start.Environment['WSLENV'] = 'TSW_WSL_REGISTRATION/u'
        $start.Environment['TSW_WSL_REGISTRATION'] = ([guid]$Target.Registration).ToString('D')
        if (!(Test-TswRunningGuest $Target)) { throw 'Stopped' }
    }
    if ($Target['Guided'] -and $action -eq 'Install') { $action = 'GuidedInstall' }
    foreach ($arg in (Get-TswGuestArguments $Target $Revision $action '-')) {
        $start.ArgumentList.Add($arg)
    }
    $bounded = $Target.Mode -ceq 'GuestPrerequisites'
    if ($bounded -and ($Target.TimeoutMs -isnot [int] -or ($Target.TimeoutMs -lt 1 -or $Target.TimeoutMs -gt 1200000))) { throw 'Invalid guest probe deadline' }
    $process = [Diagnostics.Process]::Start($start)
    try {
        if ($bounded) {
            if (!$process.WaitForExit($Target.TimeoutMs)) {
                $process.Kill($true)
                throw 'Guest prerequisites timed out'
            }
        } else { $process.WaitForExit() }
        return $process.ExitCode
    } finally {
        $process.Dispose()
    }
}

function New-TswSetupAdapters {
    return @{
        Stage = { param($target, $pin)
            & "$PSScriptRoot/stage_workspace.ps1" -Distro $target.Distro -LinuxUser $target.LinuxUser -Repository $target.Repository -ExpectedRevision $pin
        }
        GuestTools = { param($target) Initialize-TswGuestTools $target }
        Wake = { param($target)
            Invoke-TswOperatorPrompt @('--distribution',$target.Distro,'--user',$target.LinuxUser,
                '--cd','/','--exec','/usr/bin/true')
        }
        BusyPorts = {
            $ports = (Get-Content -Raw -LiteralPath "$PSScriptRoot/wsl.config.json" | ConvertFrom-Json).platformPorts
            [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() |
                Where-Object { $_.Port -in $ports } | ForEach-Object Port
        }
        Confirm = { param($message)
            Write-Host $message
            return ![Console]::IsInputRedirected -and (Read-Host 'Type yes to approve') -ceq 'yes'
        }
        Download = { param($uri, $file)
            Invoke-WebRequest -Uri $uri -OutFile $file -MaximumRedirection 0 -TimeoutSec 1200
        }
        Bridge = { param($target, $pin, $id) Get-TswBridgeRoute $target $pin $id }
        StartBridge = { param($target, $pin) Start-TswStdioBridge -Plan $target -Revision $pin }
        GuestReport = { param($target, $pin, $id)
            $arguments = Get-TswGuestArguments $target $pin Diagnose $id
            if (!(Test-TswRunningGuest $target)) { throw 'Stopped' }
            Invoke-TswGuestProcess -Arguments $arguments
        }
        Access = { param($service) Get-TswAccessStatus $service }
        Baseline = { Get-TswClassicBaseline }
        Facts = { Get-TswWindowsFacts }
        Enable = { param($feature) Enable-TswFeature $feature }
        Inventory = { Get-TswGuestInventory }
        ImportGuest = { param($plan) Import-TswUbuntu $plan }
        Guest = { Get-TswUbuntuOperator }
        SaveGuest = { param($record, $replace) Save-TswGuestRecord $record $replace }
        ReadConfig = { Read-TswConfig (Join-Path $env:USERPROFILE '.wslconfig') }
        ProfileDrive = { param($location)
            $location ??= $env:LOCALAPPDATA
            return $location -match '^[a-z]:[\\/]' -and
                [IO.Path]::GetPathRoot($location) -eq [IO.Path]::GetPathRoot($env:USERPROFILE)
        }
        SaveConfig = { param($snapshot, $changes) Save-TswConfig $snapshot $changes }
        StateRoot = { Get-TswGuestRoot }
        Registration = { param($target) Get-TswRegistrationId $target.Distro }
        Revision = { Get-TswWindowsRevision }
        UpdateSnapshot = { param($target)
            if ($target['SuccessorPreview'] -or $target['SuccessorExecution']) {
                & "$PSScriptRoot/windows_session.ps1" -Distro $target.Distro -UpdateSnapshot -SuccessorPlan $target
            } else {
                & "$PSScriptRoot/windows_session.ps1" -Distro $target.Distro -UpdateSnapshot
            }
        }
        Session = { param($target)
            & "$PSScriptRoot/windows_session.ps1" -Distro $target.Distro | Out-Null
            return $true
        }
        Running = { param($target) Test-TswRunningGuest $target }
        Verify = { param($target, $pin)
            $id = Get-TswRegistrationId $target.Distro
            $target = $target.Clone()
            $target.Registration = $id
            return (Test-TswStdioBridge -Distro $target.Distro -Revision $pin -Registration $id) -and
                (Test-TswGuestCheckout $target $pin) -and (Get-TswRegistrationId $target.Distro) -ceq $id
        }
        Linux = { param($target, $pin) Invoke-TswLinuxStage $target $pin }
    }
}
