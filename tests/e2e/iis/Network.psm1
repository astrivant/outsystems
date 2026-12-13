# Resolve an owned SQL listener from explicit host topology; keep real addresses inside the fixture.
function Get-FixtureSqlAddress {
    <#
    .SYNOPSIS
    Select an owned IPv4 address on the host default route or validate an explicit override.
    .PARAMETER HostAddresses
    IPv4 interface records observed once on the disposable host.
    .PARAMETER Routes
    IPv4 default-route records observed in the same startup boundary.
    .PARAMETER Override
    Optional literal host IPv4; it must belong to the observed host interfaces.
    .OUTPUTS
    System.String. One owned host address; ambiguous or missing topology fails before SQL admission.
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][object[]]$HostAddresses,
        [Parameter(Mandatory = $true)][object[]]$Routes,
        [string]$Override = ''
    )

    $owned = @($HostAddresses | Where-Object {
        $parsed = [Net.IPAddress]::Parse($_.IPAddress)
        $parsed.AddressFamily -eq 'InterNetwork' -and -not [Net.IPAddress]::IsLoopback($parsed) -and
            $_.IPAddress -notlike '169.254.*' -and $_.AddressState -eq 'Preferred' -and -not $_.SkipAsSource
    })
    if ($Override) {
        $parsed = [Net.IPAddress]::Parse($Override)
        if ($parsed.AddressFamily -ne 'InterNetwork' -or @($owned | Where-Object { $_.IPAddress -eq $Override }).Count -ne 1) {
            throw 'The explicit SQL address must identify one owned host IPv4 interface.'
        }
        return $Override
    }
    # NAT's gateway describes the container route; the default-route interface identifies the host service boundary.
    $ordered = @($Routes | Where-Object { $_.DestinationPrefix -eq '0.0.0.0/0' } |
        Sort-Object @{ Expression = { $_.RouteMetric + $_.InterfaceMetric } }, InterfaceIndex)
    foreach ($route in $ordered) {
        $candidates = @($owned | Where-Object { $_.InterfaceIndex -eq $route.InterfaceIndex })
        if ($candidates.Count -eq 1) { return [string]$candidates[0].IPAddress }
        if ($candidates.Count -gt 1) { throw 'The default interface has several host addresses; supply SqlHostAddress.' }
    }
    throw 'An owned default-route IPv4 interface is required; supply SqlHostAddress for another owned interface.'
}

Export-ModuleMember -Function Get-FixtureSqlAddress
