function ConvertFrom-TswConfig([string]$Text) {
    $limits = @{}
    $sections = @{}
    $installPath = $null
    $section = ''
    $insert = -1
    $offset = 0
    foreach ($line in ($Text -split '(?<=\n)')) {
        $offset += $line.Length
        $value = $line.Trim()
        if (!$value -or $value -match '^[#;]') { continue }
        if ($value -match '^\[([^\[\]]+)\]\s*(?:[#;].*)?$') {
            $section = $Matches[1]
            if ($section.Trim() -ne $section -or $sections.ContainsKey($section)) { throw 'Ambiguous section' }
            $sections[$section] = $true
            if ($section -eq 'wsl2') { $insert = $offset }
            continue
        }
        if (!$section -or $value -notmatch '^([^=\[\]]+)=(.*)$') { throw 'Invalid setting' }
        $name = $Matches[1].Trim()
        if ($section -eq 'general' -and $name -eq 'distributionInstallPath') {
            if ($null -ne $installPath) { throw 'Duplicate distribution path' }
            $installPath = $Matches[2].Trim()
        }
        if ($section -ne 'wsl2') { continue }
        $raw = ($Matches[2] -replace '\s*[#;].*$', '').Trim()
        $key = @{ memory = 'MemoryBytes'; processors = 'CpuThreads'; defaultVhdSize = 'VhdBytes'; swap = 'SwapBytes' }[$name]
        if (!$key) { continue }
        if ($limits.ContainsKey($key)) { throw 'Duplicate resource override' }
        if ($key -eq 'CpuThreads') {
            if ($raw -notmatch '^[1-9][0-9]*$') { throw 'Invalid processor count' }
            $limits[$key] = [long]$raw
        } elseif ($key -eq 'SwapBytes' -and $raw -eq '0') {
            $limits[$key] = 0L
        } else {
            if ($raw -notmatch '^([1-9][0-9]*)(MB|GB|TB)?$') { throw 'Invalid size' }
            $factor = if ($Matches[2]) { @{ MB = 1MB; GB = 1GB; TB = 1TB }[$Matches[2]] } else { 1 }
            $limits[$key] = [long]([decimal]$Matches[1] * $factor)
        }
    }
    return @{ Limits = $limits; Insert = $insert; InstallPath = $installPath }
}

function Read-TswConfig([string]$Path) {
    $exists = Test-Path -LiteralPath $Path -ErrorAction Stop
    $text = ''
    if ($exists) {
        $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Linked config' }
        $bytes = [IO.File]::ReadAllBytes($Path)
        $text = [Text.UTF8Encoding]::new($false, $true).GetString($bytes)
        if ($text -match '\x00|\r(?!\n)') { throw 'Unsupported encoding' }
    }
    $bom = [int]$text.StartsWith([char]0xfeff)
    $parsed = ConvertFrom-TswConfig ($text.Substring($bom))
    return @{
        Path = $Path; Exists = $exists; Text = $text; Limits = $parsed.Limits
        InstallPath = $parsed.InstallPath
        Insert = if ($parsed.Insert -lt 0) { -1 } else { $parsed.Insert + $bom }
    }
}

function Confirm-TswConfig($Path, $Expected) {
    $actual = Read-TswConfig $Path
    if (!$actual.Exists -or !$actual.Text.Equals($Expected)) { throw 'Configuration changed' }
}

function Save-TswConfig($Snapshot, $Changes) {
    if (!$Changes.Count) { return }
    $path = $Snapshot.Path
    $text = $Snapshot.Text
    $newline = if ($text.Contains("`n") -and !$text.Contains("`r`n")) { "`n" } else { "`r`n" }
    $lines = foreach ($key in $Changes.Keys) { "$key=$($Changes[$key])" }
    $block = ($lines -join $newline) + $newline
    $bom = [int]$text.StartsWith([char]0xfeff)
    if ($Snapshot.Insert -lt 0) {
        if ($text.Length -gt $bom -and !$text.EndsWith("`n")) { $text += $newline }
        $updated = $text + '[wsl2]' + $newline + $block
    } else {
        if ($text[$Snapshot.Insert - 1] -ne "`n") { $block = $newline + $block }
        $updated = $text.Insert($Snapshot.Insert, $block)
    }

    $temp = "$path.$([guid]::NewGuid()).tmp"
    $backup = $null
    try {
        [IO.File]::WriteAllText($temp, $updated)
        Confirm-TswConfig $temp $updated
        if ($Snapshot.Exists) {
            Confirm-TswConfig $path $Snapshot.Text
            $backup = "$path.$([guid]::NewGuid()).bak"
            [IO.File]::Replace($temp, $path, $backup)
        } else {
            [IO.File]::Move($temp, $path)
        }
        try {
            Confirm-TswConfig $path $updated
        } catch {
            $current = Read-TswConfig $path
            if ($current.Exists -and $current.Text.Equals($updated)) {
                if ($backup) { [IO.File]::Move($backup, $path, $true) }
                else { [IO.File]::Delete($path) }
            }
            throw
        }
        if ($backup) { return [IO.Path]::GetFileName($backup) }
    } finally {
        [IO.File]::Delete($temp)
    }
}
