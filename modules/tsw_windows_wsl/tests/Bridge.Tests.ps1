BeforeAll {
    . "$PSScriptRoot/../stdio.ps1"
    function Invoke-CimMethod { [CmdletBinding()]param($InputObject, $MethodName) }
    function Get-TswRegistrationId($Distro) { return '11111111-2222-3333-4444-555555555555' }
}
Describe 'Owner-session stdio bridge' {
    BeforeEach {
        $script:registration = Get-TswRegistrationId 'TSW-Test'
        $script:revision = 'a' * 40
        $script:ports = (Get-Content -Raw "$PSScriptRoot/../wsl.config.json" | ConvertFrom-Json).platformPorts
        $script:bindings = @($script:ports | ForEach-Object {
            [pscustomobject]@{ LocalPort = $_; LocalAddress = '127.0.0.1'; OwningProcess = 4242 }
        })
        Mock Get-NetTCPConnection { $script:bindings }
        Mock Get-CimInstance {
            [pscustomobject]@{
                Name = 'node.exe'
                CommandLine = "node.exe C:\tsw\stdio_bridge.mjs --platform TSW-Test $script:revision $script:registration"
                SessionId = [Diagnostics.Process]::GetCurrentProcess().SessionId
            }
        }
        Mock Invoke-CimMethod {
            [pscustomobject]@{ ReturnValue = 0; Sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value }
        }
    }
    It 'requires all platform listeners from the registered owner session' {
        Test-TswStdioBridge 'TSW-Test' $script:revision $script:registration | Should -BeTrue
        Test-TswStdioBridge 'TSW-Test' ('b' * 40) $script:registration | Should -BeFalse
        Test-TswStdioBridge 'TSW-Test' $script:revision ([guid]::NewGuid().ToString()) | Should -BeFalse
    }
    It 'rejects incomplete, split and externally exposed listeners' {
        $script:bindings[0].OwningProcess++
        Test-TswStdioBridge 'TSW-Test' $script:revision $script:registration | Should -BeFalse
        $script:bindings[0].OwningProcess--
        $script:bindings[0].LocalAddress = '0.0.0.0'
        Test-TswStdioBridge 'TSW-Test' $script:revision $script:registration | Should -BeFalse
        $script:bindings = $script:bindings[1..23]
        Test-TswStdioBridge 'TSW-Test' $script:revision $script:registration | Should -BeFalse
    }
}
