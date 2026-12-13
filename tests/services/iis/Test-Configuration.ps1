<#
.SYNOPSIS
Execute the pinned Pester suite in a fresh process with its own assembly loader.
.PARAMETER PesterModulePath
Absolute module manifest selected by the repository's pinned tooling bootstrap.
#>
[CmdletBinding()]
param([Parameter(Mandatory = $true)][string]$PesterModulePath)

function Invoke-ConfigurationTestsMain {
    <#
    .SYNOPSIS
    Load the selected Pester module and require every discovered resource configuration case to pass.
    .PARAMETER PesterModulePath
    Existing pinned module manifest path.
    .OUTPUTS
    None. Throws on module loading, empty discovery or failed configuration cases.
    #>
    [CmdletBinding()]
    param([string]$PesterModulePath)

    $ErrorActionPreference = 'Stop'
    [Console]::Error.WriteLine('[INFO] Isolated PowerShell configuration tests started')
    Import-Module $PesterModulePath
    $result = Invoke-Pester -Path @((Join-Path $PSScriptRoot 'Configuration.Tests.ps1'), (Join-Path $PSScriptRoot 'Probe.Tests.ps1'), (Join-Path $PSScriptRoot 'Readiness.Tests.ps1')) -Output Detailed -PassThru
    if ($result.FailedCount -gt 0 -or $result.PassedCount -lt 1) {
        throw 'PowerShell configuration contracts failed or discovered zero passing cases.'
    }
    [Console]::Error.WriteLine('[INFO] Isolated PowerShell configuration tests passed')
}

Invoke-ConfigurationTestsMain -PesterModulePath $PesterModulePath
