<#
.SYNOPSIS
Parse and lint the IIS e2e scripts with the repository-pinned PSScriptAnalyzer package.
.DESCRIPTION
Retrieves the official gallery module into the ignored project cache when missing.
Requires PowerShell 7.4 or later with PSResourceGet; the service fixture itself uses
Windows PowerShell 5.1 for its framework SQL client. INFO goes to stderr; -Verbose
adds native module diagnostics.
#>
[CmdletBinding()]
param()

function Invoke-TestPowerShellMain {
    [CmdletBinding()]
    param()

    $ErrorActionPreference = 'Stop'
    $root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
    # Use the same named-module discovery contract as the installed Windows image.
    $env:PSModulePath = (Join-Path $root 'services/iis/powershell') + [IO.Path]::PathSeparator + $env:PSModulePath
    $pin = Get-Content -Raw -LiteralPath (Join-Path $root '.config/windows-e2e.json') | ConvertFrom-Json
    $cache = Join-Path $root '.cache/powershell/modules'
    $module = Join-Path $cache ('PSScriptAnalyzer/' + $pin.script_analyzer_version + '/PSScriptAnalyzer.psd1')
    [Console]::Error.WriteLine('[INFO] PowerShell parse and pinned analyzer checks started')
    if (-not (Test-Path -LiteralPath $module)) {
        New-Item -ItemType Directory -Path $cache -Force | Out-Null
        Save-PSResource -Name PSScriptAnalyzer -Version $pin.script_analyzer_version -Repository PSGallery `
            -Path $cache -TrustRepository -Quiet
    }
    Import-Module $module -Force
    & (Join-Path $root 'scripts/powershell/EntryPoints.ps1')
    $paths = @((Join-Path $root 'tests/e2e/iis'), (Join-Path $root 'tests/services/iis'),
        (Join-Path $root 'services/iis'), (Join-Path $root 'scripts/powershell'), $PSCommandPath)
    $settings = @{
        IncludeDefaultRules = $true
        Rules = @{ PSUseCompatibleSyntax = @{ Enable = $true; TargetVersions = @('5.1') } }
    }
    $issues = @($paths | ForEach-Object { Invoke-ScriptAnalyzer -Path $_ -Recurse -Severity Warning, Error -Settings $settings })
    if ($issues.Count -gt 0) {
        [Console]::Error.WriteLine(($issues | Format-Table ScriptName, Line, RuleName, Message -AutoSize | Out-String))
        throw 'PowerShell analysis found required corrections.'
    }
    [Console]::Error.WriteLine('[INFO] PowerShell parse and pinned analyzer checks passed')
    $pester = Join-Path $cache ('Pester/' + $pin.pester_version + '/Pester.psd1')
    if (-not (Test-Path -LiteralPath $pester)) {
        Save-PSResource -Name Pester -Version $pin.pester_version -Repository PSGallery -Path $cache -TrustRepository -Quiet
    }
    # Pester assemblies have process lifetime; isolate the pin from runner and analyzer module state.
    $engine = Join-Path $PSHOME 'pwsh.exe'
    if (-not (Test-Path -LiteralPath $engine)) { $engine = Join-Path $PSHOME 'pwsh' }
    Push-Location ([IO.Path]::GetTempPath())
    try {
        & $engine -NoLogo -NoProfile -NonInteractive -File (Join-Path $root 'tests/services/iis/Test-Configuration.ps1') `
            -PesterModulePath $pester
        if ($LASTEXITCODE -ne 0) { throw 'The isolated PowerShell configuration suite failed.' }
    }
    finally { Pop-Location }
}

Invoke-TestPowerShellMain @PSBoundParameters
