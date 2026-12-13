Describe 'SQL-compatible disposable fixture storage' {
    BeforeAll {
        Import-Module (Join-Path $PSScriptRoot '../../e2e/iis/SqlStorage.psm1') -Force
        Import-Module (Join-Path $PSScriptRoot '../../e2e/iis/Fixture.psm1') -Force
    }
    BeforeEach {
        $script:volumes = @(
            [pscustomobject]@{ DriveLetter = 'C'; DriveType = 'Fixed'; FileSystemType = 'NTFS'; HealthStatus = 'Healthy'; SizeRemaining = 20GB },
            [pscustomobject]@{ DriveLetter = 'D'; DriveType = 'Fixed'; FileSystemType = 'NTFS'; HealthStatus = 'Healthy'; SizeRemaining = 20GB }
        )
        $script:sectors = @{
            'C:' = @('LogicalBytesPerSector : 512', 'PhysicalBytesPerSectorForAtomicity : 8192',
                'PhysicalBytesPerSectorForPerformance : 8192', 'FileSystemEffectivePhysicalBytesPerSectorForAtomicity : 4096')
            'D:' = @('LogicalBytesPerSector : 512', 'PhysicalBytesPerSectorForAtomicity : 4096',
                'PhysicalBytesPerSectorForPerformance : 4096')
        }
        $script:reader = { param([string]$Volume) $script:sectors[$Volume] }
    }
    It 'selects the observed 4 KiB volume instead of the 8 KiB system volume' {
        $storage = Get-FixtureSqlStorage -Instance RELAYaaaaaaaa -Volumes $script:volumes -ReadSectors $script:reader
        $storage.Drive | Should -Be 'D:'
        $storage.SectorBytes | Should -Be 4096
        $storage.Root | Should -Be 'D:\OutSystemsE2E\RELAYaaaaaaaa'
    }
    It 'checks the larger physical value even when filesystem effective atomicity is 4 KiB' {
        Get-FixtureSectorSize -Lines $script:sectors['C:'] | Should -Be 8192
        Get-FixtureSectorSize -Lines @('LogicalBytesPerSector : 512', 'PhysicalBytesPerSectorForAtomicity : 4096',
            'PhysicalBytesPerSectorForPerformance : 16384') | Should -Be 16384
    }
    It 'accepts supported 512-byte storage in deterministic drive order' {
        $script:sectors['C:'] = @('LogicalBytesPerSector : 512', 'PhysicalBytesPerSectorForAtomicity : 512',
            'PhysicalBytesPerSectorForPerformance : 512')
        (Get-FixtureSqlStorage -Instance RELAYaaaaaaaa -Volumes @($script:volumes[1], $script:volumes[0]) `
            -ReadSectors $script:reader).Drive | Should -Be 'C:'
    }
    It 'rejects incomplete, repeated and zero-valued sector observations' {
        { Get-FixtureSectorSize -Lines @('LogicalBytesPerSector : 512') } | Should -Throw
        { Get-FixtureSectorSize -Lines @($script:sectors['D:'] + 'PhysicalBytesPerSectorForAtomicity : 4096') } | Should -Throw
        { Get-FixtureSectorSize -Lines @('LogicalBytesPerSector : 0', 'PhysicalBytesPerSectorForAtomicity : 4096',
            'PhysicalBytesPerSectorForPerformance : 4096') } | Should -Throw
    }
    It 'refuses unsupported or unavailable candidates without inventing compatibility' {
        { Get-FixtureSqlStorage -Instance RELAYaaaaaaaa -Volumes @($script:volumes[0]) -ReadSectors $script:reader } |
            Should -Throw '*before installation*'
        $unavailable = { param([string]$Volume) throw ('Synthetic unavailable observation for ' + $Volume) }
        { Get-FixtureSqlStorage -Instance RELAYaaaaaaaa -Volumes $script:volumes -ReadSectors $unavailable } |
            Should -Throw '*before installation*'
    }
    It 'excludes unsuitable filesystem, drive health and capacity before probing' {
        $script:volumes[0].DriveType = 'Removable'
        $script:volumes[1].SizeRemaining = 1GB
        $unavailable = { param([string]$Volume) throw ('A filtered drive was queried: ' + $Volume) }
        { Get-FixtureSqlStorage -Instance RELAYaaaaaaaa -Volumes $script:volumes -ReadSectors $unavailable } |
            Should -Throw '*before installation*'
        $script:volumes[0].DriveType = 'Fixed'
        $script:volumes[0].HealthStatus = 'Warning'
        $script:volumes[1].SizeRemaining = 20GB
        $script:volumes[1].FileSystemType = 'FAT32'
        { Get-FixtureSqlStorage -Instance RELAYaaaaaaaa -Volumes $script:volumes -ReadSectors $unavailable } |
            Should -Throw '*before installation*'
    }
    It 'places instance templates and each database-file category on the same selected root' {
        $template = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '../../e2e/iis/sql/configuration.ini')
        $configuration = $template.Replace('@SQLROOT@', 'D:\OutSystemsE2E\RELAYaaaaaaaa')
        foreach ($key in @('INSTANCEDIR', 'INSTALLSQLDATADIR', 'SQLUSERDBDIR', 'SQLUSERDBLOGDIR', 'SQLTEMPDBDIR', 'SQLTEMPDBLOGDIR')) {
            $configuration | Should -Match ('(?m)^' + $key + '="D:\\OutSystemsE2E\\RELAYaaaaaaaa(?:\\[A-Za-z]+)?"')
        }
        $configuration | Should -Not -Match '@SQLROOT@'
    }
    It 'keeps storage journal paths inside their original owner root' {
        $path = Join-Path $TestDrive 'state.json'
        $state = @{ version = 1; owner = ('a' * 32); instance = 'RELAYaaaaaaaa'; sqlPort = 1433; sqlRoot = 'D:\OutSystemsE2E\RELAYaaaaaaaa' }
        $state | ConvertTo-Json | Set-Content -LiteralPath $path
        (Get-FixtureState -Path $path).sqlRoot | Should -Be $state.sqlRoot
        $state.sqlRoot = 'D:\OutSystemsE2E\RELAYbbbbbbbb'
        $state | ConvertTo-Json | Set-Content -LiteralPath $path
        { Get-FixtureState -Path $path } | Should -Throw '*storage root*'
    }
}

Describe 'SQL storage preflight owns installer admission' {
    BeforeAll {
        # The actual installer must refuse an empty volume snapshot before native Windows identity or setup access.
        if (-not (Get-Command Get-Service -ErrorAction SilentlyContinue)) {
            $missingService = { [CmdletBinding()]param([string]$Name) throw ('An unmocked Windows service lookup was attempted: ' + $Name) }
            New-Item -Path Function:script:Get-Service -Value $missingService | Out-Null
        }
        function Get-Volume { [CmdletBinding()]param() }
        function choco { [CmdletBinding()]param() }
        $script:installer = Join-Path $PSScriptRoot '../../e2e/iis/Install-Sql.ps1'
    }
    It 'fails before Chocolatey when no compatible existing volume exists' {
        Mock Get-Service { return $null }
        Mock Get-Volume { return @() }
        Mock choco { throw 'Installer admission should have failed first.' }
        $path = Join-Path $TestDrive 'state.json'
        @{ version = 1; owner = ('a' * 32); instance = 'RELAYaaaaaaaa'; sqlPort = 1433 } |
            ConvertTo-Json | Set-Content -LiteralPath $path
        { & $script:installer -StatePath $path } | Should -Throw '*before installation*'
        Should -Invoke choco -Times 0 -Exactly
        (Get-Content -Raw -LiteralPath $path) | Should -Not -Match 'sqlRoot'
    }
}
