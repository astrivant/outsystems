Describe 'Pester discovery failures remain failures' {
    It 'returns nonzero when the selected container fails before producing test cases' {
        $root = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
        $fixture = Join-Path $TestDrive 'Broken.Tests.ps1'
        Set-Content -LiteralPath $fixture -Value "throw 'synthetic container discovery failure'" -Encoding UTF8
        $module = Join-Path (Get-Module Pester).ModuleBase 'Pester.psd1'
        $engine = Join-Path $PSHOME 'pwsh.exe'
        if (-not (Test-Path -LiteralPath $engine)) { $engine = Join-Path $PSHOME 'pwsh' }
        & $engine -NoLogo -NoProfile -NonInteractive -File (Join-Path $root 'tests/services/iis/Test-Configuration.ps1') `
            -PesterModulePath $module -TestPath $fixture *> (Join-Path $TestDrive 'failed-run.log')
        $LASTEXITCODE | Should -Not -Be 0
    }
    It 'rejects a selected file that is absent before discovery' {
        $root = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
        $module = Join-Path (Get-Module Pester).ModuleBase 'Pester.psd1'
        $engine = Join-Path $PSHOME 'pwsh.exe'
        if (-not (Test-Path -LiteralPath $engine)) { $engine = Join-Path $PSHOME 'pwsh' }
        & $engine -NoLogo -NoProfile -NonInteractive -File (Join-Path $root 'tests/services/iis/Test-Configuration.ps1') `
            -PesterModulePath $module -TestPath (Join-Path $TestDrive 'missing.Tests.ps1') *> (Join-Path $TestDrive 'missing-run.log')
        $LASTEXITCODE | Should -Not -Be 0
    }

}
