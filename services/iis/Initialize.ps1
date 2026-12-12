# Initialize only the synthetic database and role-specific logins; credentials remain in process memory.
# ret::exit_code, inputs: SQL_SERVER, SQL_ADMIN_PASSWORD, SQL_READ_PASSWORD, SQL_WRITE_PASSWORD environment strings.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Write-Debug 'Starting the bounded IIS lab operation'
Add-Type -AssemblyName System.Data
$settings = @{}
foreach ($name in @('SQL_SERVER', 'SQL_ADMIN_PASSWORD', 'SQL_READ_PASSWORD', 'SQL_WRITE_PASSWORD')) {
    $settings[$name] = [Environment]::GetEnvironmentVariable($name)
    if ([string]::IsNullOrWhiteSpace($settings[$name])) { throw 'The SQL bootstrap environment is incomplete.' }
}
foreach ($name in @('SQL_READ_PASSWORD', 'SQL_WRITE_PASSWORD')) {
    if ($settings[$name].Length -lt 32 -or $settings[$name].Length -gt 128) { throw 'Lab role passwords require 32-128 characters.' }
}
Write-Information '[INFO] Starting synthetic SQL bootstrap' -InformationAction Continue
$builder = New-Object System.Data.SqlClient.SqlConnectionStringBuilder
$builder.DataSource = $settings['SQL_SERVER']
$builder.InitialCatalog = 'master'
$builder.UserID = 'sa'
$builder.Password = $settings['SQL_ADMIN_PASSWORD']
$builder.Encrypt = $true
$builder.TrustServerCertificate = $true
$builder.ConnectTimeout = 5
$connection = New-Object System.Data.SqlClient.SqlConnection($builder.ConnectionString)
try {
    $connection.Open()
    $command = $connection.CreateCommand()
    $command.CommandTimeout = 120
    $command.CommandText = Get-Content -Raw -LiteralPath 'C:\inetpub\wwwroot\Queries\bootstrap.sql'
    $command.Parameters.Add('@read_password', [System.Data.SqlDbType]::NVarChar, 128).Value = $settings['SQL_READ_PASSWORD']
    $command.Parameters.Add('@write_password', [System.Data.SqlDbType]::NVarChar, 128).Value = $settings['SQL_WRITE_PASSWORD']
    [void]$command.ExecuteNonQuery()
    $connection.ChangeDatabase('RelayLab')
    $command.Parameters.Clear()
    $command.CommandText = Get-Content -Raw -LiteralPath 'C:\inetpub\wwwroot\Queries\schema.sql'
    [void]$command.ExecuteNonQuery()
    Write-Information '[INFO] Synthetic SQL bootstrap completed' -InformationAction Continue
}
catch [System.Data.SqlClient.SqlException] {
    Write-Error ('SQL bootstrap failed with SQL error number ' + $_.Exception.Number)
    exit 1
}
finally {
    if ($null -ne $command) { $command.Dispose() }
    $connection.Dispose()
    $settings.Clear()
    [System.Data.SqlClient.SqlConnection]::ClearAllPools()
}
