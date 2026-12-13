<#
.SYNOPSIS
Probe the IIS storefront, static assets and handler liveness inside its Windows container.
.PARAMETER Address
Literal listener address from within the container; defaults to loopback.
.PARAMETER Port
Configured IIS listener port; defaults to the service's standard listener.
#>
[CmdletBinding()]
param(
    [string]$Address = '127.0.0.1',
    [ValidateRange(1, 65535)][int]$Port = 80
)

function Invoke-InvokeProbeMain {
    [CmdletBinding()]
    param(
        [string]$Address = '127.0.0.1',
        [ValidateRange(1, 65535)][int]$Port = 80
    )

    $ErrorActionPreference = 'Stop'
    $base = ([System.UriBuilder]::new('http', $Address, $Port)).Uri.AbsoluteUri.TrimEnd('/')
    Write-Information '[INFO] IIS endpoint verification started' -InformationAction Continue
    $page = $null
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        try { $page = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "$base/"; break }
        catch { Start-Sleep -Seconds 2 }
    }
    if (!$page -or $page.Content -notlike '*<title>Relay Supply | Device Store</title>*') { throw 'IIS storefront response is invalid.' }
    $asset = [regex]::Match($page.Content, 'src="(?<path>/assets/[^\"]+\.js)"')
    if (!$asset.Success) { throw 'IIS index requires a built JavaScript reference.' }
    $health = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "$base/healthz"
    if ($health.StatusCode -ne 200 -or $health.Content -notlike '*live*') { throw 'IIS handler compilation or liveness failed.' }
    foreach ($path in @($asset.Groups['path'].Value, '/relay.svg')) {
        $result = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "$base$path"
        if ($result.StatusCode -ne 200 -or !$result.Content) { throw 'An IIS static asset is unavailable.' }
    }
    Write-Information '[INFO] IIS endpoint verification passed' -InformationAction Continue
}

Invoke-InvokeProbeMain @PSBoundParameters
