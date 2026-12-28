# Owner-session transport. The guest holds the HTTP/2 server and starts node.exe via interop.
function Test-TswStdioBridge([string]$Distro, [string]$Revision, [string]$Registration) {
    try {
        if ($Distro -cnotmatch '^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\z' -or
            $Revision -cnotmatch '^[a-f0-9]{40}\z' -or
            (Get-TswRegistrationId $Distro) -cne $Registration) { return $false }
        $config = Get-Content -LiteralPath "$PSScriptRoot/wsl.config.json" -Raw | ConvertFrom-Json
        $ports = @($config.platformPorts)
        if ($ports.Count -ne 24 -or @($ports | Sort-Object -Unique).Count -ne 24) { return $false }
        $listeners = @(Get-NetTCPConnection -State Listen -ErrorAction Stop |
            Where-Object { $_.LocalPort -in $ports })
        if ($listeners.Count -ne $ports.Count -or @($listeners.LocalPort | Sort-Object -Unique).Count -ne 24 -or
            @($listeners | Where-Object LocalAddress -ne '127.0.0.1').Count) { return $false }
        $owners = @($listeners.OwningProcess | Sort-Object -Unique)
        if ($owners.Count -ne 1) { return $false }
        $process = Get-CimInstance Win32_Process -Filter "ProcessId=$($owners[0])" -OperationTimeoutSec 5 -ErrorAction Stop
        $suffix = [regex]::Escape("stdio_bridge.mjs") + '"? ' + [regex]::Escape("--platform $Distro $Revision $Registration")
        if ($process.Name -ine 'node.exe' -or $process.SessionId -ne [Diagnostics.Process]::GetCurrentProcess().SessionId -or
            $process.CommandLine -cnotmatch ("[\\/]" + $suffix + '\z')) { return $false }
        $owner = Invoke-CimMethod -InputObject $process -MethodName GetOwnerSid -ErrorAction Stop
        return $owner.ReturnValue -eq 0 -and $owner.Sid -eq [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    } catch { return $false }
}

function Wait-TswStdioBridge($Child, $Distro, $Revision, $Registration, $Clock) {
    # Cold WSL startup shares the budget with listener and owner verification.
    while (($remaining = 60000 - $Clock.ElapsedMilliseconds) -gt 0) {
        if ($Child.WaitForExit([int][Math]::Min(500L, [long]$remaining))) {
            throw "Bridge exited ($($Child.ExitCode)). Check Node, guest checkout and loopback ports."
        }
        if ($Clock.ElapsedMilliseconds -ge 60000) { break }
        if ((Test-TswStdioBridge $Distro $Revision $Registration) -and
            $Clock.ElapsedMilliseconds -lt 60000 -and !$Child.HasExited) { return }
    }
    throw 'Bridge ownership or loopback listeners unverified within 60 seconds'
}

function Start-TswStdioBridge($Plan, [string]$Revision) {
    $registration = Get-TswRegistrationId $Plan.Distro
    if ($Plan.ContainsKey('Registration') -and $Plan.Registration -cne $registration) { throw 'WSL registration changed' }
    if ((Get-TswWindowsRevision) -cne $Revision) { throw 'Bridge checkout changed' }
    if (Test-TswStdioBridge $Plan.Distro $Revision $registration) { return }
    $script = @'
set -eu
test "$WSL_DISTRO_NAME" = "$1"
test "$(/usr/bin/id -un)" = "$2"
test "$(/usr/bin/id -u)" -gt 0
test "$(pwd -P)" = "$3"
test "$(/usr/bin/findmnt -n -o FSTYPE -T .)" = ext4
test "$(/usr/bin/git rev-parse --show-toplevel)" = "$3"
test "$(/usr/bin/git rev-parse --verify HEAD)" = "$4"
dirty=$(/usr/bin/git --no-optional-locks status --porcelain --untracked-files=normal)
test -z "$dirty"
unset NODE_OPTIONS NODE_PATH
node="$HOME/.local/bin/node"
if [ ! -x "$node" ]; then node=/usr/bin/node; fi
exec "$node" modules/tsw_windows_wsl/stdio_bridge.mjs --platform "$1" "$4" "$5"
'@
    $start = [Diagnostics.ProcessStartInfo]::new("$env:SystemRoot/System32/wsl.exe")
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.Environment['WSLENV'] = ''
    foreach ($arg in @('--distribution', $Plan.Distro, '--user', $Plan.LinuxUser, '--cd', $Plan.Repository,
        '--exec', '/bin/sh', '-c', ($script -replace "`r", ''), 'tsw-bridge', $Plan.Distro,
        $Plan.LinuxUser, $Plan.Repository, $Revision, $registration)) {
        $start.ArgumentList.Add($arg)
    }
    $child = [Diagnostics.Process]::Start($start)
    try {
        Wait-TswStdioBridge $child $Plan.Distro $Revision $registration ([Diagnostics.Stopwatch]::StartNew())
    } catch {
        if (!$child.HasExited) { $child.Kill($true) }
        throw
    } finally { $child.Dispose() }
}
