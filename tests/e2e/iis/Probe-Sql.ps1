<#
.SYNOPSIS
Verify the owned container's TCP and authenticated SQL boundaries before HTTP readiness.
.DESCRIPTION
Reads generated fixture inputs once. Emits only stage booleans and numeric SQL errors;
credentials, endpoints and driver messages stay in process memory. The read-only query
uses the same role and encrypted SqlClient settings as the deployed IIS handler.
#>
[CmdletBinding()]
param()

function Invoke-ContainerSqlProbeMain {
    <#
    .SYNOPSIS
    Require a bounded TCP connection and an authenticated SQL query from this container.
    .OUTPUTS
    None. Throws a bounded diagnostic when either transport boundary fails.
    #>
    [CmdletBinding()]
    param()

    $ErrorActionPreference = 'Stop'
    $source = @{}
    foreach ($key in @('SQL_SERVER', 'SQL_PASSWORD', 'OUTSYSTEMS_ROLE')) {
        $source[$key] = [Environment]::GetEnvironmentVariable($key)
    }
    if ($source.OUTSYSTEMS_ROLE -notin @('read', 'write')) {
        throw 'The owned SQL probe requires a valid role.'
    }
    if ([string]::IsNullOrWhiteSpace($source.SQL_PASSWORD)) {
        throw 'The owned SQL probe requires a credential.'
    }
    if ($source.SQL_SERVER -notmatch '^tcp:(?<host>[0-9.]+),(?<port>[0-9]+)$') {
        throw 'The owned SQL probe requires its TCP fixture endpoint.'
    }
    $address = [Net.IPAddress]::Parse($Matches.host)
    $port = [int]$Matches.port
    if ($port -lt 1024 -or $port -gt 65535) { throw 'The owned SQL listener port is invalid.' }
    $tcp = [Net.Sockets.TcpClient]::new()
    try {
        $pending = $tcp.BeginConnect($address, $port, $null, $null)
        try {
            if (-not $pending.AsyncWaitHandle.WaitOne(3000)) { throw [TimeoutException]::new() }
            $tcp.EndConnect($pending)
        }
        finally { $pending.AsyncWaitHandle.Close() }
    }
    catch [Net.Sockets.SocketException], [TimeoutException] {
        $code = 0
        $failure = $_.Exception.GetBaseException()
        if ($failure -is [Net.Sockets.SocketException]) { $code = $failure.NativeErrorCode }
        $timedOut = $failure -is [TimeoutException]
        [Console]::Error.WriteLine('[INFO] Container SQL boundary: tcp=False authenticated=False socket_code=' + $code + ' timed_out=' + $timedOut)
        throw 'The owned container failed its bounded SQL TCP probe.'
    }
    finally { $tcp.Close() }

    $builder = [System.Data.SqlClient.SqlConnectionStringBuilder]::new()
    $builder.DataSource = $source.SQL_SERVER
    $builder.InitialCatalog = 'outsystems'
    $builder.UserID = 'relay_' + $source.OUTSYSTEMS_ROLE
    $builder.Password = $source.SQL_PASSWORD
    $builder.Encrypt = $true
    $builder.TrustServerCertificate = $true
    $builder.ConnectTimeout = 5
    $builder.Pooling = $false
    $connection = [System.Data.SqlClient.SqlConnection]::new($builder.ConnectionString)
    try {
        $connection.Open()
        $command = $connection.CreateCommand()
        try {
            $command.CommandTimeout = 5
            $command.CommandText = 'SELECT 1'
            if ([int]$command.ExecuteScalar() -ne 1) { throw 'The owned SQL probe returned another result.' }
        }
        finally { $command.Dispose() }
        [Console]::Error.WriteLine('[INFO] Container SQL boundary: tcp=True authenticated=True')
    }
    catch [System.Data.SqlClient.SqlException] {
        [Console]::Error.WriteLine('[INFO] Container SQL boundary: tcp=True authenticated=False sql_number=' + $_.Exception.Number)
        throw 'The owned container failed its authenticated SQL probe.'
    }
    finally {
        $connection.Dispose()
        $builder.Clear()
        $source.Clear()
    }
}

Invoke-ContainerSqlProbeMain
