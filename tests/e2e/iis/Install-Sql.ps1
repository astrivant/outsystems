<#
.SYNOPSIS
Install and configure an owned SQL Server Express instance on a disposable Windows test host.
.PARAMETER StatePath
Credential-free journal written by Test-EndToEnd.ps1 before installation.
.DESCRIPTION
Requires administrator rights and the pinned Chocolatey package. Windows integrated
authentication bootstraps SQL; mixed mode serves the two application logins while sa
stays disabled. The instance name and TCP port are verified before application queries.
#>
[CmdletBinding()]
param([Parameter(Mandatory)][string]$StatePath)

function Invoke-InstallSqlMain {
    [CmdletBinding()]
    param([Parameter(Mandatory)][string]$StatePath)

    $ErrorActionPreference = 'Stop'
    Import-Module (Join-Path $PSScriptRoot 'Fixture.psm1') -Force
    Import-Module (Join-Path $PSScriptRoot 'SqlStorage.psm1') -Force
    $state = Get-FixtureState -Path $StatePath
    $root = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
    $pin = Get-Content -Raw -LiteralPath (Join-Path $root '.config/windows-e2e.json') | ConvertFrom-Json
    $serviceName = 'MSSQL$' + $state.instance
    if (Get-Service -Name $serviceName -ErrorAction SilentlyContinue) { throw 'The fixture SQL instance already exists.' }

    # Setup's instance templates and all database-file categories share the verified existing volume.
    $storage = Get-FixtureSqlStorage -Instance $state.instance -Volumes @(Get-Volume)
    if (Test-Path -LiteralPath $storage.Root) { throw 'The selected owned SQL fixture directory already exists.' }
    $state | Add-Member -NotePropertyName sqlRoot -NotePropertyValue $storage.Root
    $state | ConvertTo-Json | Set-Content -LiteralPath $StatePath -Encoding UTF8

    # The generated installer input contains local account configuration and zero passwords.
    $principal = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $configuration = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'sql/configuration.ini')
    $configuration = $configuration.Replace('@INSTANCE@', $state.instance).Replace('@ADMIN@', $principal).Replace('@SQLROOT@', $storage.Root)
    $configurationPath = Join-Path (Split-Path -Parent $StatePath) 'sql-configuration.ini'
    try {
        Set-Content -LiteralPath $configurationPath -Value $configuration -Encoding UTF8
        Write-Stage 'Installing pinned SQL Server Express on the disposable Windows host'
        & choco install $pin.sql_package --version=$($pin.sql_version) --yes --no-progress --limit-output `
            --execution-timeout=900 --params="/ConfigurationFile:$configurationPath"
        if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne 3010) {
            & (Join-Path $PSScriptRoot 'Get-SetupFailure.ps1') -StatePath $StatePath
            throw 'SQL Server Express installation failed; filtered setup diagnostics were retained.'
        }
    }
    finally { Remove-Item -LiteralPath $configurationPath -Force -ErrorAction SilentlyContinue }

    # Resolve the installed instance's registry identity instead of assuming an engine-version prefix.
    $instances = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Microsoft SQL Server\Instance Names\SQL'
    $instanceKey = $instances.($state.instance)
    if ($instanceKey -notmatch '^MSSQL16\.') { throw 'The fixture requires the pinned SQL Server 2022 engine.' }
    $engine = 'HKLM:\SOFTWARE\Microsoft\Microsoft SQL Server\' + $instanceKey + '\MSSQLServer'
    Set-ItemProperty -LiteralPath $engine -Name LoginMode -Value 2
    Set-ItemProperty -LiteralPath ($engine + '\SuperSocketNetLib\Tcp') -Name Enabled -Value 1
    Set-ItemProperty -LiteralPath ($engine + '\SuperSocketNetLib\Tcp') -Name ListenOnAllIPs -Value 1
    Set-ItemProperty -LiteralPath ($engine + '\SuperSocketNetLib\Tcp\IPAll') -Name TcpDynamicPorts -Value ''
    Set-ItemProperty -LiteralPath ($engine + '\SuperSocketNetLib\Tcp\IPAll') -Name TcpPort -Value ([string]$state.sqlPort)
    Restart-Service -Name $serviceName -Force
    (Get-Service -Name $serviceName).WaitForStatus('Running', [TimeSpan]::FromSeconds(30))
    Wait-FixtureDatabase -State $state
    $connection = Open-FixtureDatabase -State $state -Database master
    try { Invoke-FixtureQuery -Connection $connection -Path (Join-Path $PSScriptRoot 'sql/budget.sql') }
    finally { $connection.Dispose() }
    Write-Stage 'Owned SQL instance configured with a fixed TCP port and bounded memory'
}

Invoke-InstallSqlMain @PSBoundParameters
