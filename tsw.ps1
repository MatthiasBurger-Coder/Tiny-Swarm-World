#requires -Version 7.3
# Forward only the supported commands to the registered, already-running WSL2 guest.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$command = $args
$moduleRoot = Join-Path $PSScriptRoot 'modules/tsw_windows_wsl'
foreach ($scriptName in 'checkpoint','session_registration','setup_plan','setup_adapters','provision',
    'provision_adapters','successor_session','simple_update') {
    . "$moduleRoot/$scriptName.ps1"
}
$result = Invoke-TswSimpleUpdate $command (New-TswSetupAdapters)
if ($result.Message) {
    if ($result.Dispatched) {
        [Console]::Error.WriteLine($result.Message)
    } elseif ($command -ccontains '--json') {
        @{ status = 'blocked'; diagnostics = @($result.Message) } | ConvertTo-Json -Compress
    } else {
        Write-Output $result.Message
    }
}
exit $result.Code
