Describe 'Owned SQL host topology' {
    BeforeAll {
        Import-Module (Join-Path $PSScriptRoot '../../e2e/iis/Network.psm1') -Force
    }
    BeforeEach {
        $script:addresses = @(
            [pscustomobject]@{ IPAddress = '127.0.0.1'; InterfaceIndex = 1; AddressState = 'Preferred'; SkipAsSource = $false },
            [pscustomobject]@{ IPAddress = '192.0.2.20'; InterfaceIndex = 2; AddressState = 'Preferred'; SkipAsSource = $false },
            [pscustomobject]@{ IPAddress = '198.51.100.1'; InterfaceIndex = 3; AddressState = 'Preferred'; SkipAsSource = $false }
        )
        $script:routes = @([pscustomobject]@{ DestinationPrefix = '0.0.0.0/0'; InterfaceIndex = 2; RouteMetric = 10; InterfaceMetric = 5 })
    }
    It 'uses the host default-route interface instead of assuming the container gateway is the host service' {
        Get-FixtureSqlAddress -HostAddresses $script:addresses -Routes $script:routes | Should -Be '192.0.2.20'
    }
    It 'permits an explicit different owned interface' {
        Get-FixtureSqlAddress -HostAddresses $script:addresses -Routes $script:routes -Override '198.51.100.1' |
            Should -Be '198.51.100.1'
    }
    It 'rejects an override outside the owned host and loopback' {
        foreach ($address in @('203.0.113.1', '127.0.0.1', '::1')) {
            { Get-FixtureSqlAddress -HostAddresses $script:addresses -Routes $script:routes -Override $address } | Should -Throw
        }
    }
    It 'requires explicit selection when a route has multiple source addresses' {
        $script:addresses += [pscustomobject]@{
            IPAddress = '192.0.2.21'; InterfaceIndex = 2; AddressState = 'Preferred'; SkipAsSource = $false
        }
        { Get-FixtureSqlAddress -HostAddresses $script:addresses -Routes $script:routes } | Should -Throw '*several host addresses*'
    }
    It 'rejects topology with no owned default-route address' {
        { Get-FixtureSqlAddress -HostAddresses $script:addresses -Routes @() } | Should -Throw
    }
}
