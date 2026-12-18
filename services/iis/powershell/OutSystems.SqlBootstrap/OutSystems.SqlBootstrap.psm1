using module OutSystems.SqlConfiguration

# Execute the canonical database bootstrap while owning every SQL resource and its cleanup.
class SqlBootstrap {
    hidden [SqlBootstrapConfiguration] $_configuration
    hidden [string] $_queryDirectory

    # Configuration::SqlBootstrapConfiguration, QueryDirectory::string -> runner; retains caller-owned configuration.
    SqlBootstrap([SqlBootstrapConfiguration] $configuration, [string] $queryDirectory) {
        $this._configuration = $configuration
        $this._queryDirectory = $queryDirectory
    }

    # ret::void; creates the synthetic database/logins/schema and closes commands, connections and pooled sessions.
    # SQL failures report their numeric code and propagate a bounded error without a connection string.
    [void] Run() {
        [Console]::Error.WriteLine('[INFO] Synthetic SQL bootstrap started')
        $builder = $this._configuration.ConnectionSettings()
        $connection = [System.Data.SqlClient.SqlConnection]::new($builder.ConnectionString)
        $command = $null
        try {
            $connection.Open()
            $command = $connection.CreateCommand()
            $command.CommandTimeout = 120
            $command.CommandText = Get-Content -Raw -LiteralPath (Join-Path $this._queryDirectory 'bootstrap.sql')
            $this._configuration.BindRoleParameters($command)
            [void]$command.ExecuteNonQuery()
            $connection.ChangeDatabase('outsystems')
            $command.Parameters.Clear()
            $command.CommandText = Get-Content -Raw -LiteralPath (Join-Path $this._queryDirectory 'schema.sql')
            [void]$command.ExecuteNonQuery()
            [Console]::Error.WriteLine('[INFO] Synthetic SQL bootstrap completed')
        }
        catch [System.Data.SqlClient.SqlException] {
            [Console]::Error.WriteLine('[ERROR] SQL bootstrap failed: code=' + $_.Exception.Number)
            throw [InvalidOperationException]::new('SQL bootstrap failed; inspect the numeric diagnostic.')
        }
        finally {
            if ($null -ne $command) { $command.Dispose() }
            $connection.Dispose()
            $builder.Clear()
            [System.Data.SqlClient.SqlConnection]::ClearAllPools()
        }
    }
}

function Invoke-OutSystemsSqlBootstrap {
    <#
    .SYNOPSIS
    Execute the typed bootstrap from explicit inputs while owning its disposable configuration.
    .PARAMETER Inputs
    Caller-owned SQL endpoint, authentication mode and role credentials; retained input remains unchanged.
    .PARAMETER QueryDirectory
    Directory containing canonical repository SQL resources.
    .OUTPUTS
    None. SQL and input failures propagate after the owned configuration is disposed.
    #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][hashtable]$Inputs, [Parameter(Mandatory = $true)][string]$QueryDirectory)

    $configuration = [SqlBootstrapConfiguration]::new($Inputs)
    try { [SqlBootstrap]::new($configuration, $QueryDirectory).Run() }
    finally { $configuration.Dispose() }
}

Export-ModuleMember -Function Invoke-OutSystemsSqlBootstrap
