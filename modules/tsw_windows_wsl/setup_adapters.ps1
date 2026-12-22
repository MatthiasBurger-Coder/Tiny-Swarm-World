function Get-TswWindowsRevision {
    if (!$IsWindows) { throw 'Windows required' }
    $root = (Get-Item -LiteralPath "$PSScriptRoot/../..").FullName
    $gitArgs = @('--no-optional-locks', '-C', $root)
    $top = & git.exe @gitArgs rev-parse --show-toplevel 2>$null
    if ($LASTEXITCODE -or !$top -or [IO.Path]::GetFullPath($top) -ne $root) { throw 'Wrong checkout' }
    $head = & git.exe @gitArgs rev-parse --verify HEAD 2>$null
    if ($LASTEXITCODE) { throw 'Unknown revision' }
    $dirty = & git.exe @gitArgs status --porcelain --untracked-files=normal 2>$null
    if ($LASTEXITCODE -or $dirty) { throw 'Unreviewed checkout' }
    return $head
}

function Get-TswWorkspaceArguments($Target, $Revision, $Minimum, $Source) {
    return @('--distribution', $Target.Distro, '--user', $Target.LinuxUser, '--cd', '/',
        '--exec', '/usr/bin/python3', '-I', '-S', '-B', '-', $Target.Distro, $Target.LinuxUser,
        $Target.Repository, $Revision, [string]$Minimum, $Source)
}

function Test-TswRunningGuest($Target) {
    $names = & "$env:SystemRoot/System32/wsl.exe" --list --running --quiet 2>$null
    if ($LASTEXITCODE) { return $false }
    return @($names | ForEach-Object { ($_ -replace '\x00', '').Trim() }) -ccontains $Target.Distro
}

function Test-TswVerificationEvent([string]$Line) {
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

function Test-TswGuestCheckout($Target, $Revision) {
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
unset TSW_INFRA_ROOT PYTHONHOME
export PYTHONPATH=. PYTHONNOUSERSITE=1
python=.tiny-swarm-world/install-venv/bin/python
"$python" -B - <<'PY'
from importlib.util import find_spec
from pathlib import Path
for package, directory in (("tiny_swarm_world", "modules/tsw_core/src"),
                           ("tsw_core", "modules/tsw_core"),
                           ("modules.tsw_windows_wsl", "modules/tsw_windows_wsl")):
    if Path(find_spec(package).origin).resolve() != Path.cwd() / directory / "__init__.py":
        raise SystemExit(1)
PY
export TSW_HOST_BINDINGS_PATH="$PWD/.tiny-swarm-world/wsl-host-binding/host-bindings.json"
export TSW_REPOSITORY_ROOT="$PWD"
exec "$python" -B -m modules.tsw_windows_wsl --check
'@
    $wslArgs = @('--distribution', $Target.Distro, '--user', $Target.LinuxUser,
        '--cd', $Target.Repository, '--exec', '/bin/sh', '-c', ($probe -replace "`r", ''),
        'tsw-check', $Target.Distro, $Target.LinuxUser, $Target.Repository, $Revision)
    return Test-TswVerificationEvent (Invoke-TswGuestProcess -Arguments $wslArgs)
}

function New-TswSetupAdapters {
    return @{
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
        Revision = { Get-TswWindowsRevision }
        Session = { param($target)
            & "$PSScriptRoot/windows_session.ps1" -Distro $target.Distro | Out-Null
            return $true
        }
        Running = { param($target) Test-TswRunningGuest $target }
        Verify = { param($target, $pin) Test-TswGuestCheckout $target $pin }
    }
}
