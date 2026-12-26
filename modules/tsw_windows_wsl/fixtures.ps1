#requires -Version 7.3
param([string]$Step, [string]$RunId, [string]$Plan)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$config = Get-Content -Raw -LiteralPath $Plan | ConvertFrom-Json -AsHashtable
$target = @{ Distro = 'TSW-Ubuntu'; LinuxUser = $config.user; Repository = $config.repository }
$baseline = Join-Path $PSScriptRoot "$RunId-baseline.json"

function Get-LabInventory {
    $items = @(wsl.exe --list --quiet | ForEach-Object { $_.Replace([string][char]0,'').Trim() } |
        Where-Object { $_ -and $_ -ne 'TSW-Ubuntu' } | Sort-Object)
    if ($LASTEXITCODE) { throw 'WSL inventory unavailable' }
    $settings = Join-Path $HOME '.wslconfig'
    $hash = if (Test-Path -LiteralPath $settings) { (Get-FileHash -LiteralPath $settings).Hash } else { 'absent' }
    return @{ other = ($items -join '|'); settings = $hash }
}

function Invoke-ProfileStep {
    $path = Join-Path $PSScriptRoot 'site.ps1'
    if ((Get-FileHash -LiteralPath $path).Hash -ne $config.site_sha256) { throw 'Unapproved site adapter' }
    $reply = & $path -Step $Step -RunId $RunId -Plan $Plan
    if ($reply -isnot [hashtable]) { throw 'Missing observation' }
    return $reply
}

function Invoke-LabGuestProbe([string]$Mode) {
    . ./modules/tsw_windows_wsl/setup_adapters.ps1
    . ./modules/tsw_windows_wsl/provision.ps1
    . ./modules/tsw_windows_wsl/provision_adapters.ps1
    $probe = $target.Clone()
    $probe.Mode = $Mode
    $original = (Get-TswGuestInventory).Record
    $clock = [Diagnostics.Stopwatch]::StartNew()
    do {
        $inventory = Get-TswGuestInventory
        Assert-TswOwnedGuest $inventory $original
        Assert-TswOwnedGuest $inventory $inventory.Record
        if ($inventory.Record.Status -cne 'verified' -or $inventory.Record.Revision -cne $config.candidate -or
            $inventory.Record.UbuntuSha256 -cne $config.image_sha256) { throw 'Unexpected platform guest' }
        if ($Mode -ceq 'GuestPrerequisites') {
            $remaining = 1200000 - $clock.ElapsedMilliseconds
            if ($remaining -le 0) { break }
            $probe.TimeoutMs = [int]$remaining
        }
        $code = Invoke-TswLinuxStage $probe $config.candidate
        Assert-TswOwnedGuest (Get-TswGuestInventory) $original
        if ($code -isnot [int]) { throw 'Missing guest probe result' }
        if ($code -eq 0) { return }
        if ($Mode -cne 'GuestPrerequisites' -or $code -ne 20) {
            [Console]::Error.WriteLine("WSL-13 $Mode failed (exit $code)")
            exit $code
        }
        if ($clock.ElapsedMilliseconds -ge 1190000) { break }
        Start-Sleep -Seconds 10
    } while ($clock.Elapsed.TotalMinutes -lt 20)
    throw 'Guest prerequisites timed out'
}

function Install-LabAccessRuntime {
    if ($config.track -cne 'platform' -or $config.user -cne 'tswoperator' -or
        $config.install_access_runtime -isnot [bool] -or !$config.install_access_runtime) {
        throw 'Missing platform access runtime approval'
    }
    $module = './modules/tsw_windows_wsl'
    . "$module/provision.ps1"
    . "$module/provision_adapters.ps1"
    $inventory = Get-TswGuestInventory
    Assert-TswOwnedGuest $inventory $inventory.Record
    if ($inventory.Record.Status -cne 'verified' -or $inventory.Record.Revision -cne $config.candidate -or
        $inventory.Record.UbuntuSha256 -cne $config.image_sha256) { throw 'Unexpected platform guest' }
    $bytes = [IO.File]::ReadAllBytes((Resolve-Path "$module/access_runtime.py").Path)
    $pin = '7CB86F4BE227CA6C8B813B0C21AD3A00809E3B79BE4DD17E4ABF426889B78D62'
    if ([Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)) -cne $pin) {
        throw 'Unreviewed access installer'
    }
    # Only the reviewed Windows bytes run as root. The owner downloads into
    # an isolated directory and the offline installer rechecks every digest.
    $install = @'
import base64, hashlib, os, pathlib, pwd, runpy, stat, subprocess, sys, tempfile
data = base64.b64decode(sys.stdin.buffer.readline().strip(), validate=True)
if hashlib.sha256(data).hexdigest().upper() != sys.argv[1] or os.environ.get("WSL_DISTRO_NAME") != "TSW-Ubuntu":
    raise SystemExit(1)
owner = pwd.getpwnam("tswoperator")
if owner.pw_uid < 1000 or os.geteuid() != 0:
    raise SystemExit(1)
with tempfile.TemporaryDirectory(dir="/root") as root, tempfile.TemporaryDirectory(dir="/tmp") as work:
    stage = pathlib.Path(root)
    script = stage / "access_runtime.py"
    script.write_bytes(data)
    pins = runpy.run_path(str(script))["WHEELS"]
    os.chown(work, owner.pw_uid, owner.pw_gid)
    python = ["/usr/bin/python3", "-I", "-S", "-B"]
    subprocess.run([*python, "-", "--download", work + "/files"], input=data, check=True,
                   user=owner.pw_uid, group=owner.pw_gid, extra_groups=[], env={"HOME": work})
    directory = os.open(work + "/files", os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for name, digest in pins.items():
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            with os.fdopen(fd, "rb") as wheel:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_uid != owner.pw_uid or info.st_nlink != 1:
                    raise SystemExit(1)
                payload = wheel.read(16 * 1024 * 1024 + 1)
            if hashlib.sha256(payload).hexdigest() != digest:
                raise SystemExit(1)
            (stage / name).write_bytes(payload)
    finally:
        os.close(directory)
    subprocess.run([*python, str(script), "--install-from", root], check=True)
'@
    [Convert]::ToBase64String($bytes) | wsl.exe -d TSW-Ubuntu -u root --cd / --exec /usr/bin/python3 -I -S -B -c ($install -replace "`r",'') $pin *> $null
    if ($LASTEXITCODE) { throw 'Access runtime provisioning failed' }
}

switch ($Step) {
    'baseline' {
        $baselineCheck = Invoke-ProfileStep
        if ($baselineCheck.ready -isnot [bool] -or !$baselineCheck.ready) { throw 'Site unavailable' }
        Get-LabInventory | ConvertTo-Json | Set-Content -LiteralPath $baseline
        return @{ready=$true}
    }
    'observe-preview' {
        $prior = Get-Content -LiteralPath $baseline -Raw | ConvertFrom-Json
        $after = Get-LabInventory
        return @{readonly=($after.settings -eq $prior.settings -and $after.other -eq $prior.other); intervention=$false}
    }
    'stage-and-bind' {
        $handoff = $config.ContainsKey('guest_prerequisites')
        if ($handoff -and ($config.track -cne 'platform' -or $config.guest_prerequisites -isnot [string] -or
            $config.guest_prerequisites -cne 'operator' -or [Console]::IsInputRedirected)) {
            throw 'Unapproved prerequisite handoff'
        }
        & ./modules/tsw_windows_wsl/stage_workspace.ps1 @target *> $null
        if ($LASTEXITCODE) { throw 'Stage failed' }
        if ($config.ContainsKey('install_access_runtime')) { Install-LabAccessRuntime }
        $access = @('-d','TSW-Ubuntu','-u',$config.user,'--cd',$config.repository,'--exec',
            '/usr/bin/python3','-I','-S','-B','modules/tsw_windows_wsl/access_runtime.py',
            '--distro','TSW-Ubuntu','--prepare-binding')
        wsl.exe @access *> $null
        if ($LASTEXITCODE) { throw 'Binding preview failed' }
        wsl.exe @access --apply *> $null
        if ($LASTEXITCODE) { throw 'Binding failed' }
        if ($handoff) {
            Invoke-LabGuestProbe GuestPrerequisites
        }
        return @{ok=$true}
    }
    'confirm-environment' {
        # The controller has now completed PreviewLinux and PrepareLinux.
        if ($config.ContainsKey('guest_prerequisites')) {
            if ($config.track -cne 'platform' -or $config.guest_prerequisites -cne 'operator') {
                throw 'Unapproved prerequisite handoff'
            }
            Invoke-LabGuestProbe ValidateConfiguration
        }
        return Invoke-ProfileStep
    }
    'observe-provision' {
        $sha = wsl.exe -d TSW-Ubuntu -u $config.user --cd $config.repository --exec git rev-parse HEAD
        if ($LASTEXITCODE) { throw 'Guest checkout inaccessible' }
        $info = (wsl.exe -l -v | Out-String).Replace([string][char]0,'')
        wsl.exe -d TSW-Ubuntu -u $config.user --cd $config.repository --exec test -d .tiny-swarm-world/wsl-host-binding
        return @{wsl2=($info -match '(?m)TSW-Ubuntu\s+.+\s+2\s*$'); binding=($LASTEXITCODE -eq 0)
                 revision=($sha -ceq $config.candidate); intervention=$false}
    }
    'observe-prepare' {
        # The observer has no terminal. Only a successful handoff writes "returned".
        $module = './modules/tsw_windows_wsl'
        . "$module/provision.ps1"
        . "$module/provision_adapters.ps1"
        . "$module/checkpoint.ps1"
        $inventory = Get-TswGuestInventory
        $record = $inventory.Record
        Assert-TswOwnedGuest $inventory $record
        if ($record.Status -cne 'verified' -or $record.Revision -cne $config.candidate -or
            $record.UbuntuSha256 -cne $config.image_sha256) { throw 'Unexpected platform guest' }
        $expected = Get-TswCheckpointRecord $target $config.candidate ([guid]$record.Id).ToString('D') 'prepare'
        $expected.Phase = 'returned'
        $item = Get-Item -LiteralPath (Join-Path (Get-TswGuestRoot) 'TSW-Ubuntu.prepare.json') -Force
        if ($item.Length -gt 8192 -or $item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'Unsafe preparation checkpoint'
        }
        $raw = [IO.File]::ReadAllText($item.FullName)
        return @{prepared=$raw.Equals((ConvertTo-Json $expected -Compress)); intervention=$false}
    }
    'observe-cleanup' {
        $reply = Invoke-ProfileStep
        $prior = Get-Content -LiteralPath $baseline -Raw | ConvertFrom-Json
        $after = Get-LabInventory
        $reply.unrelated = $reply.unrelated -and $after.other -eq $prior.other
        $reply.settings = $reply.settings -and $after.settings -eq $prior.settings
        return $reply
    }
    default { return Invoke-ProfileStep }
}
