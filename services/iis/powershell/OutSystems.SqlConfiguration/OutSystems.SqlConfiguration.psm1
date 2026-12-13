using module OutSystems.Environment

# Own validated SQL bootstrap inputs; credential-bearing state remains inside this instance and SDK commands.
class SqlBootstrapConfiguration : System.IDisposable {
    hidden [hashtable] $_values
    hidden [bool] $_disposed = $false

    # Source::hashtable -> configuration; clones the caller's snapshot and rejects incomplete credentials.
    SqlBootstrapConfiguration([hashtable] $source) {
        $mode = [string]$source['SQL_BOOTSTRAP_AUTHENTICATION']
        if ([string]::IsNullOrWhiteSpace($mode)) { $mode = 'Password' }
        if ($mode -notin @('Password', 'Integrated')) { throw [ArgumentException]::new('Select Password or Integrated bootstrap authentication.') }
        $required = @('SQL_SERVER', 'SQL_READ_PASSWORD', 'SQL_WRITE_PASSWORD')
        if ($mode -eq 'Password') { $required += 'SQL_ADMIN_PASSWORD' }
        foreach ($name in $required) {
            if (-not $source.ContainsKey($name) -or $source[$name] -isnot [string] -or [string]::IsNullOrWhiteSpace($source[$name])) {
                throw [ArgumentException]::new('Required bootstrap input is missing: ' + $name)
            }
        }
        foreach ($name in @('SQL_READ_PASSWORD', 'SQL_WRITE_PASSWORD')) {
            if ($source[$name].Length -lt 32 -or $source[$name].Length -gt 128) {
                throw [ArgumentException]::new('Bootstrap role credentials require 32-128 characters: ' + $name)
            }
        }
        $this._values = @{}
        foreach ($name in $required) { $this._values[$name] = $source[$name] }
        $this._values['SQL_BOOTSTRAP_AUTHENTICATION'] = $mode
    }

    # ret::SqlBootstrapConfiguration; reads required process inputs and the optional authentication mode once at startup.
    static [SqlBootstrapConfiguration] FromEnvironment() {
        $snapshot = [ProcessEnvironment]::Read(@('SQL_SERVER', 'SQL_ADMIN_PASSWORD', 'SQL_READ_PASSWORD', 'SQL_WRITE_PASSWORD', 'SQL_BOOTSTRAP_AUTHENTICATION'))
        return [SqlBootstrapConfiguration]::new($snapshot)
    }

    # ret::SqlConnectionStringBuilder; caller owns the secret-bearing SDK builder and its lifetime.
    [System.Data.SqlClient.SqlConnectionStringBuilder] ConnectionSettings() {
        if ($this._disposed) { throw [ObjectDisposedException]::new('SqlBootstrapConfiguration') }
        $builder = [System.Data.SqlClient.SqlConnectionStringBuilder]::new()
        $builder['Data Source'] = $this._values['SQL_SERVER']
        $builder['Initial Catalog'] = 'master'
        if ($this._values['SQL_BOOTSTRAP_AUTHENTICATION'] -eq 'Integrated') {
            $builder['Integrated Security'] = $true
        }
        else {
            $builder['User ID'] = 'sa'
            $builder['Password'] = $this._values['SQL_ADMIN_PASSWORD']
        }
        $builder['Encrypt'] = $true
        $builder['TrustServerCertificate'] = $true
        $builder['Connect Timeout'] = 5
        return $builder
    }

    # Command::SqlCommand -> ret::void; mutates only the supplied command's bound role parameters.
    [void] BindRoleParameters([System.Data.SqlClient.SqlCommand] $command) {
        if ($this._disposed) { throw [ObjectDisposedException]::new('SqlBootstrapConfiguration') }
        $command.Parameters.Add('@read_password', [System.Data.SqlDbType]::NVarChar, 128).Value = $this._values['SQL_READ_PASSWORD']
        $command.Parameters.Add('@write_password', [System.Data.SqlDbType]::NVarChar, 128).Value = $this._values['SQL_WRITE_PASSWORD']
    }

    # ret::string; representations expose a bounded type description.
    [string] ToString() {
        return 'SqlBootstrapConfiguration [redacted]'
    }

    # ret::void; release this instance's references after the bootstrap runner has closed its commands.
    [void] Dispose() {
        $this._values.Clear()
        $this._disposed = $true
    }
}
