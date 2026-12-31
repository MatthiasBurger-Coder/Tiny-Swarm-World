function Enable-TswFeature($Feature) {
    switch ($Feature) {
        'VirtualMachinePlatform' {
            $result = Enable-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform -NoRestart -ErrorAction Stop
            return $result.RestartNeeded
        }
        'WSL' {
            & "$env:SystemRoot/System32/wsl.exe" --install --no-distribution | Out-Host
            if ($LASTEXITCODE -eq 3010) { return $true }
            if ($LASTEXITCODE) { throw 'WSL installation incomplete' }
        }
        default { throw 'Unexpected feature' }
    }
}

function Get-TswGuestRoot {
    Join-Path $env:LOCALAPPDATA 'TinySwarmWorld/WSL'
}

function Get-TswGuestInventory {
    $root = Get-TswGuestRoot
    $state = Join-Path $root 'guest.json'
    $key = 'HKCU:/Software/Microsoft/Windows/CurrentVersion/Lxss'
    $target = $null
    $defaultId = $null
    if (Test-Path -LiteralPath $key) {
        $defaultId = (Get-ItemProperty -LiteralPath $key).PSObject.Properties['DefaultDistribution']?.Value
        $ids = @()
        foreach ($entry in Get-ChildItem -LiteralPath $key) {
            $item = Get-ItemProperty -LiteralPath $entry.PSPath
            if (!$item.PSObject.Properties['DistributionName']) { continue }
            $ids += $entry.PSChildName
            if ($item.DistributionName -ne 'TSW-Ubuntu') { continue }
            if ($target) { throw 'Duplicate registration' }
            $target = @{
                Name = $item.DistributionName; Id = $entry.PSChildName; Version = $item.Version
                Path = [IO.Path]::GetFullPath(($item.BasePath -replace '^\\\\\?\\', '')).TrimEnd('\')
            }
        }
        if ($ids.Count -and $defaultId -notin $ids) { throw 'Unknown default' }
    }
    return @{
        Target = $target; DefaultId = $defaultId
        ExpectedPath = Join-Path $root 'TSW-Ubuntu'
        Record = if (Test-Path -LiteralPath $state) {
            Read-TswGuestRecord $state
        }
    }
}

function Import-TswUbuntu($Plan) {
    $image = Get-Item -LiteralPath $Plan.Image -ErrorAction Stop
    $destination = Join-Path (Get-TswGuestRoot) 'TSW-Ubuntu'
    if (Test-Path -LiteralPath $destination) { throw 'Existing storage' }
    # Keep the verified file open without write or delete sharing through import.
    $stream = [IO.File]::OpenRead($image.FullName)
    try {
        if ((Get-FileHash -InputStream $stream -Algorithm SHA256).Hash -ne $Plan.Digest) { throw 'Digest mismatch' }
        [IO.Directory]::CreateDirectory((Get-TswGuestRoot)) | Out-Null
        & "$env:SystemRoot/System32/wsl.exe" --import TSW-Ubuntu $destination $image.FullName --version 2 *> $null
        if ($LASTEXITCODE) { throw 'Import failed' }
    } finally { $stream.Dispose() }
}

function ConvertTo-TswGuestRecord($Record) {
    $data = [ordered]@{
        Version = 1; Revision = [string]$Record.Revision; Distro = 'TSW-Ubuntu'
        Id = [string]$Record.Id; LinuxUser = 'tswoperator'; UbuntuSha256 = [string]$Record.UbuntuSha256
        Status = [string]$Record.Status
    }
    $registration = [guid]::Empty
    if ($data.Revision -cnotmatch '^[a-f0-9]{40}\z' -or $data.UbuntuSha256 -notmatch '^[a-f0-9]{64}\z' -or
        $data.Status -cnotin 'registered','verified' -or ![guid]::TryParse($data.Id, [ref]$registration)) {
        throw 'Invalid provisioning record'
    }
    if ($data.Status -ceq 'verified') {
        $data.Ubuntu = '24.04'
        $data.WslVersion = 2
        $data.EffectiveResources = [ordered]@{}
        foreach ($field in 'CpuThreads','MemoryBytes','FreeDiskBytes') {
            $value = [long]$Record.EffectiveResources[$field]
            if ($value -le 0) { throw 'Invalid guest capacity' }
            $data.EffectiveResources[$field] = $value
        }
    }
    return ConvertTo-Json $data -Compress
}

function Read-TswGuestRecord($Path) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.Length -gt 8192 -or $item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Unsafe provisioning record'
    }
    $raw = [IO.File]::ReadAllText($Path)
    $record = ConvertFrom-Json $raw -AsHashtable
    if ($record -isnot [hashtable] -or !$raw.Equals((ConvertTo-TswGuestRecord $record))) {
        throw 'Invalid provisioning record'
    }
    return $record
}

function Save-TswGuestRecord($Record, [bool]$Replace) {
    $path = Join-Path (Get-TswGuestRoot) 'guest.json'
    Write-TswCheckpoint $path (ConvertTo-TswGuestRecord $Record) $Replace
}

function Invoke-TswOperatorPrompt([string[]]$Arguments) {
    # Inherit the console even when the lab suppresses PowerShell output.
    if ([Console]::IsInputRedirected -or [Console]::IsErrorRedirected) {
        throw 'Operator setup requires an interactive console for password and sudo prompts'
    }
    $start = [Diagnostics.ProcessStartInfo]::new("$env:SystemRoot/System32/wsl.exe")
    $start.UseShellExecute = $false
    $start.Environment.Remove('WSLENV') | Out-Null
    foreach ($argument in $Arguments) { $start.ArgumentList.Add($argument) }
    $process = [Diagnostics.Process]::Start($start)
    try {
        $process.WaitForExit()
        return $process.ExitCode
    } finally { $process.Dispose() }
}

function Get-TswUbuntuOperator {
    $wsl = "$env:SystemRoot/System32/wsl.exe"
    $target = @('--distribution', 'TSW-Ubuntu', '--cd', '/')
    $prepare = @'
set -eu
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
test "$WSL_DISTRO_NAME" = TSW-Ubuntu
. /etc/os-release
test "$ID" = ubuntu && test "$VERSION_ID" = 24.04 || exit 1
test "$(uname -m)" = x86_64
test "$(cat /proc/1/comm)" = systemd
test "$(findmnt -no FSTYPE -T /home)" = ext4
command -v sudo >/dev/null
if ! id tswoperator >/dev/null 2>&1; then
    test ! -e /home/tswoperator
    useradd -m -s /bin/bash -G sudo -c 'Tiny Swarm World operator' tswoperator
fi
test "$(id -u tswoperator)" -ge 1000
test "$(getent passwd tswoperator | cut -d: -f5-6)" = 'Tiny Swarm World operator:/home/tswoperator'
test "$(stat -c %u /home/tswoperator)" = "$(id -u tswoperator)"
id -nG tswoperator | grep -qw sudo
if test "$(getent shadow tswoperator | cut -d: -f2)" = '!'; then
    passwd tswoperator
fi
'@
    $setup = $target + @('--user','root','--exec','/bin/sh','-c',($prepare -replace "\r",''))
    if ((Invoke-TswOperatorPrompt $setup) -ne 0) { throw 'Guest preparation failed' }
    $operator = @('--user','tswoperator','--exec')
    $verify = $target + $operator + @('/usr/bin/sudo','-k','-u','root','--','/usr/bin/test','-r','/etc/shadow')
    if ((Invoke-TswOperatorPrompt $verify) -ne 0) { throw 'Sudo unavailable' }
    $measure = @'
set -eu
export PATH=/usr/bin:/bin LC_ALL=C
test "$(id -un)" = tswoperator
test "$(id -u)" -gt 0
getconf _NPROCESSORS_ONLN
awk '/^MemTotal:/ {print $2}' /proc/meminfo
df -B1 --output=avail /home/tswoperator | tail -1
'@
    $values = @(& $wsl @target @operator /bin/sh -c ($measure -replace "\r",''))
    if ($LASTEXITCODE -or $values.Count -ne 3 -or ($values -notmatch '^\s*[1-9]\d*\s*$')) {
        throw 'Unknown effective resources'
    }
    return @{ CpuThreads = [int]$values[0]; MemoryBytes = [long]$values[1] * 1KB; FreeDiskBytes = [long]$values[2] }
}

function Initialize-TswGuestTools($target) {
    $script = @'
set -eu
test "$WSL_DISTRO_NAME" = TSW-Ubuntu
test "$(/usr/bin/id -un)" = tswoperator
command -v node.exe >/dev/null && command -v wslpath >/dev/null || exit 1
if ! test -x /usr/bin/git || ! test -x /usr/bin/python3; then
    printf 'Install Git and Python 3 from Ubuntu in TSW-Ubuntu? Type yes: '
    read -r answer
    test "$answer" = yes || exit 130
    /usr/bin/sudo /usr/bin/apt-get update
    /usr/bin/sudo /usr/bin/apt-get install --no-remove git python3
fi
'@
    Invoke-TswOperatorPrompt @('--distribution',$target.Distro,'--user',$target.LinuxUser,
        '--cd','/','--exec','/bin/sh','-c',($script -replace "\r",''))
}
