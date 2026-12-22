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
            $record = Get-Content -LiteralPath $state -Raw | ConvertFrom-Json -AsHashtable
            if ($record -isnot [hashtable] -or $record.Status -notin 'registered','verified') { throw 'Invalid state' }
            $record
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

function Save-TswGuestRecord($Record, [bool]$Replace) {
    $path = Join-Path (Get-TswGuestRoot) 'guest.json'
    $temp = "$path.$([guid]::NewGuid()).tmp"
    try {
        [IO.File]::WriteAllText($temp, ($Record | ConvertTo-Json))
        [IO.File]::Move($temp, $path, $Replace)
    } finally { [IO.File]::Delete($temp) }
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
    & $wsl @target --user root --exec /bin/sh -c ($prepare -replace "\r",'') | Out-Host
    if ($LASTEXITCODE) { throw 'Guest preparation failed' }
    $operator = @('--user','tswoperator','--exec')
    & $wsl @target @operator /usr/bin/sudo -k -u root -- /usr/bin/test -r /etc/shadow | Out-Host
    if ($LASTEXITCODE) { throw 'Sudo unavailable' }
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
