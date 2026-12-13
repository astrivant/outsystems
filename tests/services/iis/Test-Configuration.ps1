<#
.SYNOPSIS
Execute the pinned Pester suite in a fresh process with its own assembly loader.
.PARAMETER TestPath
Optional explicit Pester files; the default selects all maintained IIS contracts.
.PARAMETER PesterModulePath
Absolute module manifest selected by the repository's pinned tooling bootstrap.
#>
[CmdletBinding()]
param([Parameter(Mandatory = $true)][string]$PesterModulePath, [string[]]$TestPath = @())

function Invoke-ConfigurationTestsMain {
    <#
    .SYNOPSIS
    Load the selected Pester module and require every discovered resource configuration case to pass.
    .PARAMETER PesterModulePath
    Existing pinned module manifest path.
    .PARAMETER TestPath
    Explicit selected files, otherwise the maintained default set.
    .OUTPUTS
    None. Throws on module loading, empty discovery or failed configuration cases.
    #>
    [CmdletBinding()]
    param([string]$PesterModulePath, [string[]]$TestPath = @())

    $ErrorActionPreference = 'Stop'
    [Console]::Error.WriteLine('[INFO] Isolated PowerShell configuration tests started')
    Import-Module $PesterModulePath
    $paths = if ($TestPath.Count -gt 0) {
        $TestPath
    }
    else {
        @(
            (Join-Path $PSScriptRoot 'Configuration.Tests.ps1'),
            (Join-Path $PSScriptRoot 'Probe.Tests.ps1'),
            (Join-Path $PSScriptRoot 'Readiness.Tests.ps1'),
            (Join-Path $PSScriptRoot 'Admission.Tests.ps1'),
            (Join-Path $PSScriptRoot 'Timing.Tests.ps1'),
            (Join-Path $PSScriptRoot 'Runner.Tests.ps1')
        )
    }
    # Explicit selection is a contract: a missing path fails before discovery can silently skip it.
    foreach ($path in $paths) {
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw 'A selected IIS contract file is missing.' }
    }
    $result = Invoke-Pester -Path $paths -Output Detailed -PassThru
    if ($result.Result -ne 'Passed' -or $result.FailedCount -gt 0 -or $result.PassedCount -lt 1) {
        throw 'PowerShell configuration contracts failed or discovered zero passing cases.'
    }
    [Console]::Error.WriteLine('[INFO] Isolated PowerShell configuration tests passed')
}

Invoke-ConfigurationTestsMain -PesterModulePath $PesterModulePath -TestPath $TestPath
