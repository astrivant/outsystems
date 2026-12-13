# Shared lifecycle and SQL boundaries for the disposable Windows fixture.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Write-Stage {
    <# .SYNOPSIS Write bounded operational context to stderr. #>
    param([Parameter(Mandatory)][string]$Message)
    [Console]::Error.WriteLine('[INFO] ' + $Message)
}

function Get-FixtureState {
    <# .SYNOPSIS Read a credential-free journal and require its deterministic owned names. #>
    param([Parameter(Mandatory)][string]$Path)
    $state = Get-Content -Raw -LiteralPath $Path | ConvertFrom-Json
    if ($state.version -ne 1 -or $state.owner -cnotmatch '^[a-f0-9]{32}$' -or
        $state.instance -cne ('RELAY' + $state.owner.Substring(0, 8)) -or
        $state.sqlPort -lt 1024 -or $state.sqlPort -gt 65535) {
        throw 'The SQL fixture journal has an invalid ownership contract.'
    }
    if ($state.PSObject.Properties.Name -contains 'sqlRoot') {
        $sqlRoot = [string]$state.sqlRoot
        if ($sqlRoot -cnotmatch '^[A-Z]:\\OutSystemsE2E\\' -or
            $sqlRoot -cne ($sqlRoot.Substring(0, 2) + '\OutSystemsE2E\' + $state.instance)) {
            throw 'The SQL fixture storage root differs from its journal ownership contract.'
        }
    }
    return $state
}

function Open-FixtureDatabase {
    <# .SYNOPSIS Open an integrated-auth connection and verify the actual SQL instance before use. #>
    param([Parameter(Mandatory)][psobject]$State, [string]$Database = 'outsystems')
    Add-Type -AssemblyName System.Data
    $builder = New-Object System.Data.SqlClient.SqlConnectionStringBuilder
    $builder['Data Source'] = 'tcp:127.0.0.1,' + $State.sqlPort
    $builder['Initial Catalog'] = $Database
    $builder['Integrated Security'] = $true
    $builder['Encrypt'] = $true
    $builder['TrustServerCertificate'] = $true
    $builder['Connect Timeout'] = 3
    $builder['Pooling'] = $false
    $connection = New-Object System.Data.SqlClient.SqlConnection($builder.ConnectionString)
    try {
        $connection.Open()
        $command = $connection.CreateCommand()
        try {
            $command.CommandTimeout = 5
            $command.CommandText = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'sql/identity.sql')
            if ([string]$command.ExecuteScalar() -ine $State.instance) {
                throw 'The connected SQL instance differs from the fixture ownership journal.'
            }
        }
        finally { $command.Dispose() }
        return $connection
    }
    catch {
        $connection.Dispose()
        throw
    }
}

function Invoke-FixtureQuery {
    <# .SYNOPSIS Execute an owned SQL file with bound parameters; dispose the command after completion. #>
    param(
        [Parameter(Mandatory)][System.Data.SqlClient.SqlConnection]$Connection,
        [Parameter(Mandatory)][string]$Path,
        [hashtable]$Parameters = @{},
        [switch]$Scalar
    )
    $command = $Connection.CreateCommand()
    try {
        $command.CommandTimeout = 60
        $command.CommandText = Get-Content -Raw -LiteralPath $Path
        foreach ($name in $Parameters.Keys) {
            $command.Parameters.Add($name, [System.Data.SqlDbType]::NVarChar, 128).Value = $Parameters[$name]
        }
        if ($Scalar) { return $command.ExecuteScalar() }
        [void]$command.ExecuteNonQuery()
    }
    finally { $command.Dispose() }
}

function Wait-FixtureDatabase {
    <# .SYNOPSIS Require the owned SQL engine to accept authenticated queries within a bounded retry window. #>
    param([Parameter(Mandatory)][psobject]$State)
    for ($attempt = 0; $attempt -lt 8; $attempt++) {
        try {
            $connection = Open-FixtureDatabase -State $State -Database master
            $connection.Dispose()
            Write-Stage 'Owned SQL instance is accepting authenticated queries'
            return
        }
        catch [System.Data.SqlClient.SqlException] {
            if ($attempt -eq 7) { throw 'Owned SQL instance remained unavailable after eight probes.' }
            Start-Sleep -Seconds ([Math]::Min(4, [Math]::Pow(2, $attempt)))
        }
    }
}

function Write-FixtureReadinessDiagnostic {
    <#
    .SYNOPSIS
    Report only allowlisted runtime flags and SQL error numbers after a failed readiness deadline.
    .PARAMETER Url
    Owned readiness endpoint; the adjacent status route supplies bounded diagnostic fields.
    .OUTPUTS
    None. Diagnostic failure preserves the caller's primary readiness error.
    #>
    param([Parameter(Mandatory)][string]$Url)
    try {
        $target = [UriBuilder]::new($Url)
        $target.Path = '/status'
        $response = Invoke-WebRequest -Uri $target.Uri -UseBasicParsing -TimeoutSec 3
        $status = $response.Content | ConvertFrom-Json
        Write-Stage ('IIS readiness diagnostic: runtime=' + [bool]$status.runtimeConfigured +
            ' sql_configured=' + [bool]$status.sqlConfigured + ' sql_number=' + [int]$status.lastSqlErrorNumber +
            ' sql_class=' + [int]$status.lastSqlErrorClass + ' sql_state=' + [int]$status.lastSqlErrorState)
    }
    catch [Net.WebException], [ArgumentException], [Management.Automation.RuntimeException] {
        Write-Stage 'IIS readiness diagnostic: status_probe=unavailable'
    }
}

function Wait-FixtureEndpoint {
    <# .SYNOPSIS Require an actual IIS endpoint to return success after SQL and handler startup. #>
    param([Parameter(Mandatory)][string]$Url)
    $lastStatus = 0
    $transport = 'Success'
    for ($attempt = 0; $attempt -lt 10; $attempt++) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 6
            $lastStatus = [int]$response.StatusCode
            $transport = 'Success'
            if ($response.StatusCode -eq 200) { return }
        }
        catch [System.Net.WebException] {
            $transport = $_.Exception.Status.ToString()
            $lastStatus = 0
            if ($_.Exception.Response -is [Net.HttpWebResponse]) {
                $lastStatus = [int]$_.Exception.Response.StatusCode
                $_.Exception.Response.Close()
            }
            Write-Verbose ('IIS endpoint pending at attempt ' + ($attempt + 1))
        }
        if ($attempt -lt 9) { Start-Sleep -Seconds ([Math]::Min(4, [Math]::Pow(2, $attempt))) }
    }
    Write-FixtureReadinessDiagnostic -Url $Url
    throw ('The owned IIS endpoint failed its bounded readiness probes: transport=' + $transport + ' status=' + $lastStatus)
}

Export-ModuleMember -Function Write-Stage, Get-FixtureState, Open-FixtureDatabase, Invoke-FixtureQuery, Wait-FixtureDatabase, Wait-FixtureEndpoint
