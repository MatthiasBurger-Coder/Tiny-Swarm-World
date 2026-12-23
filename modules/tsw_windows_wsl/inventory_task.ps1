#requires -Version 7.3
#requires -RunAsAdministrator
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\z')][string]$Distro,
    [Parameter(Mandatory,ParameterSetName='Apply')][switch]$Apply,
    [Parameter(Mandatory,ParameterSetName='Remove')][switch]$Remove
)
$ErrorActionPreference = 'Stop'
$root = 'C:\ProgramData\TinySwarmWorld'
$dir = "$root\SessionInventory"
$taskName = 'TinySwarmWorld-SessionInventory'
$owner = [Security.Principal.WindowsIdentity]::GetCurrent()
$config = "$root\WslBridge\bundle\tws-wsl-bridge.config.json"
$exe = 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe'
$arguments = "-NoLogo -NoProfile -NonInteractive -File `"$dir\probe.ps1`""
$description = "Tiny Swarm World inventory v1 $($owner.User.Value) $Distro"
. "$PSScriptRoot/session_registration.ps1"
Assert-TswProtectedPath $root
$existing = @(Get-ScheduledTask -TaskPath '\' | Where-Object TaskName -eq $taskName)
if ($Remove) {
    Assert-TswProtectedPath $dir
    if ($existing.Count -ne 1 -or $existing[0].Description -cne $description -or
        $existing[0].Actions.Count -ne 1 -or $existing[0].Actions[0].Execute -ne $exe -or
        $existing[0].Actions[0].Arguments -cne $arguments -or $existing[0].State -ne 'Ready') {
        throw 'Inspect the existing inventory task'
    }
    Unregister-ScheduledTask -InputObject $existing[0] -Confirm:$false
    foreach ($file in 'probe.ps1','result.json','result.json.tmp') {
        if (Test-Path -LiteralPath "$dir\$file") { Remove-Item -LiteralPath "$dir\$file" }
    }
    [IO.Directory]::Delete($dir)
    return
}
if (!$Apply -or $existing.Count -or (Test-Path -LiteralPath $dir)) { throw 'Inventory target occupied or not approved' }
foreach ($path in "$root\WslBridge","$root\WslBridge\bundle",$config,
    "$root\WslBridge\bundle\tws-wsl-bridge.ps1","$root\WslBridge\bundle\ports.yaml",
    "$root\WslBridge\bundle\tws-wsl-bridge-service.ps1") { Assert-TswProtectedPath $path }
if ((Get-Content -LiteralPath $config -Raw | ConvertFrom-Json).distro -cne $Distro) { throw 'Wrong distribution' }
$source = Get-Content -LiteralPath "$PSScriptRoot/inventory_probe.ps1" -Raw
$probe = $source.Replace('__CONFIG_HASH__', (Get-FileHash -LiteralPath $config).Hash)
$acl = [Security.AccessControl.DirectorySecurity]::new()
$acl.SetSecurityDescriptorSddlForm("O:BAG:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;$($owner.User.Value))")
[IO.FileSystemAclExtensions]::Create([IO.DirectoryInfo]::new($dir), $acl)
Assert-TswProtectedPath $dir
[IO.File]::WriteAllText("$dir\probe.ps1", $probe)
$fileAcl = Get-Acl -LiteralPath "$dir\probe.ps1"
$fileAcl.SetOwner([Security.Principal.SecurityIdentifier]::new('S-1-5-32-544'))
Set-Acl -LiteralPath "$dir\probe.ps1" -AclObject $fileAcl
Assert-TswProtectedPath "$dir\probe.ps1"
$action = New-ScheduledTaskAction -Execute $exe -Argument $arguments -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $owner.Name
$principal = New-ScheduledTaskPrincipal -UserId $owner.Name -LogonType Interactive -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::FromMinutes(4)) -MultipleInstances IgnoreNew
$task = Register-ScheduledTask -TaskName $taskName -TaskPath '\' -Description $description -Action $action `
    -Trigger $trigger -Principal $principal -Settings $settings
$scheduler = New-Object -ComObject 'Schedule.Service'
$scheduler.Connect()
$registered = $scheduler.GetFolder('\').GetTask($taskName)
$registered.SetSecurityDescriptor('O:BAG:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)', 0x10)
Start-ScheduledTask -InputObject $task
