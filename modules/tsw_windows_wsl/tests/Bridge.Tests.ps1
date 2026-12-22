BeforeAll {
    # Dot sourcing loads functions only. Give the Windows path constructor a disposable root on Linux.
    $originalWindows = $env:windir
    try {
        if (!$IsWindows) { $env:windir = $TestDrive }
        . "$PSScriptRoot/../bridge/modules/tsw_windows_wsl/bootstrap/tws-wsl-bridge.ps1"
    } finally { $env:windir = $originalWindows }
}

Describe 'Loopback bridge reconciliation' {
    BeforeEach {
        $config = [pscustomobject]@{ listenAddress = '127.0.0.1'; hostsAddress = '127.0.0.1' }
        $routes = @([pscustomobject]@{ ListenPort = 443; ConnectPort = 443 })
        $script:prior = [pscustomobject]@{
            contractVersion = 2; serviceName = 'TinySwarmWorldWslBridge'; agentMode = 'windows-service'
            listenAddress = '127.0.0.1'; wslIp = '192.0.2.1'; mappings = $routes
        }
        $script:records = @([pscustomobject]@{
            ListenAddress = '127.0.0.1'; ListenPort = 443; ConnectAddress = '192.0.2.1'; ConnectPort = 443
        })
        Mock Get-ProtectedBridgeState { $script:prior }
        Mock Get-PortProxyRecords { $script:records }
        Mock Remove-PortProxy { $script:records = @() }
        Mock Add-PortProxy {
            $script:records += [pscustomobject]@{
                ListenAddress = $ListenAddress; ListenPort = $ListenPort
                ConnectAddress = $ConnectAddress; ConnectPort = $ConnectPort
            }
        }
    }

    It 'selects one eth0 address and refuses ambiguous routing' {
        Mock Invoke-WslShellText { '[{"addr_info":[{"scope":"global","local":"192.0.2.1"}]}]' }
        Mock Invoke-WslShellText { '[{"dev":"eth0","gateway":"192.0.2.254"}]' } -ParameterFilter { $Command -like '*route*' }
        Get-WslIp $config | Should -Be '192.0.2.1'
        Mock Invoke-WslShellText { '[{"dev":"eth0"},{"dev":"eth1"}]' } -ParameterFilter { $Command -like '*route*' }
        { Get-WslIp $config } | Should -Throw '*one NAT route*'
    }

    It 'replaces an owned old address once and leaves the repeat unchanged' {
        Reconcile-PortProxy $config '192.0.2.2' $routes
        $script:prior.wslIp = '192.0.2.2'
        Reconcile-PortProxy $config '192.0.2.2' $routes
        Should -Invoke Remove-PortProxy -Times 1 -Exactly
        Should -Invoke Add-PortProxy -Times 1 -Exactly
        $script:records.Count | Should -Be 1
        $script:records[0].ConnectAddress | Should -Be '192.0.2.2'
    }

    It 'rejects duplicate, foreign and unowned tuples before mutation' {
        $script:records += $script:records[0]
        { Reconcile-PortProxy $config '192.0.2.2' $routes } | Should -Throw '*Duplicate*'
        $script:records = @($script:records[0])
        $script:prior.wslIp = '192.0.2.3'
        { Reconcile-PortProxy $config '192.0.2.2' $routes } | Should -Throw '*Foreign*'
        $script:prior = $null
        { Reconcile-PortProxy $config '192.0.2.1' $routes } | Should -Throw '*unowned*'
        Should -Invoke Remove-PortProxy -Times 0
        Should -Invoke Add-PortProxy -Times 0
    }

    It 'restores the previous tuple after failed verification' {
        Mock Test-PortProxyMappingsReady { $false }
        { Reconcile-PortProxy $config '192.0.2.2' $routes } | Should -Throw '*verification failed*'
        $script:records.Count | Should -Be 1
        $script:records[0].ConnectAddress | Should -Be '192.0.2.1'
    }

    It 'restores the old address when publishing ownership fails' {
        { Reconcile-PortProxy $config '192.0.2.2' $routes { throw 'publication failed' } } |
            Should -Throw '*publication failed*'
        $script:records.Count | Should -Be 1
        $script:records[0].ConnectAddress | Should -Be '192.0.2.1'
    }

    It 'preserves unrelated hosts bytes and refuses edits inside the managed block' {
        $HostsPath = Join-Path $TestDrive 'hosts'
        $prefix = [byte[]](35, 32, 195, 164, 32, 13, 10, 13, 10)
        [IO.File]::WriteAllBytes($HostsPath, $prefix)
        $desired = Get-ReconciledHostsContent $config @('test.tsw.local')
        [IO.File]::WriteAllBytes($HostsPath, [Text.Encoding]::GetEncoding(28591).GetBytes($desired))
        $script:prior | Add-Member NoteProperty hostsAddress '127.0.0.1'
        $script:prior | Add-Member NoteProperty hostNames @('test.tsw.local')
        $outside = Remove-ManagedHostsBlock
        [Text.Encoding]::GetEncoding(28591).GetBytes($outside) | Should -Be $prefix
        $script:prior.hostNames = @('other.tsw.local')
        { Remove-ManagedHostsBlock } | Should -Throw '*ambiguous*'
    }

    It 'preserves a replacement that appeared during rollback' {
        Mock Test-PortProxyMappingsReady {
            $script:records[0].ConnectAddress = '192.0.2.3'
            return $false
        }
        { Reconcile-PortProxy $config '192.0.2.2' $routes } | Should -Throw '*Rollback refused*'
        $script:records[0].ConnectAddress | Should -Be '192.0.2.3'
    }

    It 'blocks wildcard exposure and existing firewall exceptions' {
        $config.listenAddress = '0.0.0.0'
        { Reconcile-PortProxy $config '192.0.2.2' $routes } | Should -Throw '*loopback*'
        Mock Get-FirewallRuleSnapshot { @{ Rules = @('foreign') } }
        Test-FirewallRulesReady $config $routes | Should -BeFalse
        Should -Invoke Remove-PortProxy -Times 0
    }
}
