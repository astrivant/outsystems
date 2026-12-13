# Build encrypted fixture connections using the canonical SqlClient keywords.
function ConvertTo-SqlProbeConfiguration {
    <#
    .SYNOPSIS
    Project explicit role inputs into a caller-owned secret-bearing SQL builder.
    .PARAMETER Source
    Caller-owned SQL_SERVER, SQL_PASSWORD and OUTSYSTEMS_ROLE snapshot; it stays unchanged.
    .OUTPUTS
    System.Data.SqlClient.SqlConnectionStringBuilder. Caller clears it after closing its connection.
    #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][hashtable]$Source)

    if ($Source.OUTSYSTEMS_ROLE -notin @('read', 'write')) { throw 'A known SQL role is required.' }
    $builder = [System.Data.SqlClient.SqlConnectionStringBuilder]::new()
    # PowerShell adapts dictionary members through keywords, including canonical spaces in these names.
    $builder['Data Source'] = $Source.SQL_SERVER
    $builder['Initial Catalog'] = 'outsystems'
    $builder['User ID'] = 'relay_' + $Source.OUTSYSTEMS_ROLE
    $builder['Password'] = $Source.SQL_PASSWORD
    $builder['Encrypt'] = $true
    $builder['TrustServerCertificate'] = $true
    $builder['Connect Timeout'] = 5
    $builder['Pooling'] = $false
    return $builder
}

Export-ModuleMember -Function ConvertTo-SqlProbeConfiguration
