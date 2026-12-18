Describe 'Container SQL probe acceptance' {
    BeforeAll {
        Import-Module (Join-Path $PSScriptRoot '../../e2e/iis/SqlProbe.psm1') -Force
    }
    It 'uses supported SQL keywords and preserves the source role configuration' {
        $source = @{ SQL_SERVER = 'tcp:192.0.2.20,14333'; SQL_PASSWORD = 'synthetic-test-value'; OUTSYSTEMS_ROLE = 'read' }
        $builder = ConvertTo-SqlProbeConfiguration -Source $source
        try {
            $builder['Data Source'] | Should -Be 'tcp:192.0.2.20,14333'
            $builder['Initial Catalog'] | Should -Be 'outsystems'
            $builder['User ID'] | Should -Be 'relay_read'
            $builder['Connect Timeout'] | Should -Be 5
            $builder['Encrypt'] | Should -BeTrue
            $builder['TrustServerCertificate'] | Should -BeTrue
            $builder['Pooling'] | Should -BeFalse
            $source.Keys.Count | Should -Be 3
        }
        finally { $builder.Clear() }
    }
    It 'exits nonzero on validation failure before opening a network socket' {
        $previous = [Environment]::GetEnvironmentVariable('OUTSYSTEMS_ROLE')
        $engine = Join-Path $PSHOME 'pwsh.exe'
        if (-not (Test-Path -LiteralPath $engine)) { $engine = Join-Path $PSHOME 'pwsh' }
        try {
            [Environment]::SetEnvironmentVariable('OUTSYSTEMS_ROLE', 'invalid')
            & $engine -NoLogo -NoProfile -NonInteractive -File (Join-Path $PSScriptRoot '../../e2e/iis/Probe-Sql.ps1') `
                *> (Join-Path $TestDrive 'probe-failure.log')
            $LASTEXITCODE | Should -Be 1
        }
        finally { [Environment]::SetEnvironmentVariable('OUTSYSTEMS_ROLE', $previous) }
    }
}
