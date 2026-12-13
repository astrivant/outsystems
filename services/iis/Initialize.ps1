using module ./powershell/SqlConfiguration.psm1
using module ./powershell/SqlBootstrap.psm1

<#
.SYNOPSIS
Initialize the synthetic SQL database using typed configuration and an owned bootstrap runner.
.PARAMETER QueryDirectory
Canonical SQL resources copied into the image; override for an isolated bootstrap fixture.
.DESCRIPTION
Requires SQL_SERVER, SQL_ADMIN_PASSWORD, SQL_READ_PASSWORD and SQL_WRITE_PASSWORD.
SQL_BOOTSTRAP_AUTHENTICATION selects Password (default) or Integrated for native fixtures.
Reads inputs once, binds role credentials as SQL parameters and releases the owned
configuration after commands and connections close. INFO goes to stderr; -Verbose
and -Debug enable the standard PowerShell diagnostic controls.
#>
[CmdletBinding()]
param([string]$QueryDirectory = 'C:\inetpub\wwwroot\Queries')

function Invoke-SqlBootstrapMain {
    <#
    .SYNOPSIS
    Own bootstrap configuration and its cleanup around one runner execution.
    .PARAMETER QueryDirectory
    String path containing the fixed bootstrap and schema queries.
    .OUTPUTS
    None. SQL failures preserve a terminating error after resource cleanup.
    #>
    [CmdletBinding()]
    param([string]$QueryDirectory)

    $ErrorActionPreference = 'Stop'
    $configuration = [SqlBootstrapConfiguration]::FromEnvironment()
    try { [SqlBootstrap]::new($configuration, $QueryDirectory).Run() }
    finally { $configuration.Dispose() }
}

Invoke-SqlBootstrapMain -QueryDirectory $QueryDirectory
