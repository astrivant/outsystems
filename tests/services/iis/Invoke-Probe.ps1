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

function Get-IisProbeResponse {
    <#
    .SYNOPSIS
    Fetch one startup endpoint with bounded transient retries and fail permanent errors immediately.
    .PARAMETER Uri
    Local container endpoint to fetch; response bodies and failure payloads stay out of diagnostics.
    .OUTPUTS
    System.Object. Successful native web response; throws the final transport or HTTP failure.
    #>
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][uri]$Uri)

    for ($attempt = 0; $attempt -lt 5; $attempt++) {
        try { return Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Uri $Uri }
        catch [Net.WebException] {
            $failure = $_.Exception
            $retry = $failure.Status -in @([Net.WebExceptionStatus]::Timeout, [Net.WebExceptionStatus]::ConnectFailure,
                [Net.WebExceptionStatus]::ConnectionClosed, [Net.WebExceptionStatus]::KeepAliveFailure,
                [Net.WebExceptionStatus]::ReceiveFailure, [Net.WebExceptionStatus]::SendFailure)
            if ($failure.Response -is [Net.HttpWebResponse]) {
                $status = [int]$failure.Response.StatusCode
                $retry = $status -in @(408, 429, 500, 502, 503, 504)
                $failure.Response.Close()
            }
            if (-not $retry -or $attempt -eq 4) { throw }
            [Console]::Error.WriteLine('[INFO] IIS startup endpoint retry: path=' + $Uri.AbsolutePath + ' attempt=' + ($attempt + 1))
            Start-Sleep -Seconds ([Math]::Min(4, [Math]::Pow(2, $attempt)))
        }
    }
}

function Invoke-InvokeProbeMain {
    [CmdletBinding()]
    param(
        [string]$Address = '127.0.0.1',
        [ValidateRange(1, 65535)][int]$Port = 80
    )

    $ErrorActionPreference = 'Stop'
    $base = ([System.UriBuilder]::new('http', $Address, $Port)).Uri.AbsoluteUri.TrimEnd('/')
    Write-Information '[INFO] IIS endpoint verification started' -InformationAction Continue
    # Startup admission precedes storefront checks so cold workers receive their resolved resource budgets.
    $startup = Get-IisProbeResponse -Uri "$base/startupz"
    if ($startup.Content -notlike '*configured*') { throw 'IIS startup response lacks applied runtime configuration.' }
    $page = Get-IisProbeResponse -Uri "$base/"
    if ($page.Content -notlike '*<title>Relay Supply | Device Store</title>*') { throw 'IIS storefront response is invalid.' }
    $asset = [regex]::Match($page.Content, 'src="(?<path>/assets/[^\"]+\.js)"')
    if (!$asset.Success) { throw 'IIS index requires a built JavaScript reference.' }
    $health = Get-IisProbeResponse -Uri "$base/healthz"
    if ($health.StatusCode -ne 200 -or $health.Content -notlike '*live*') { throw 'IIS handler compilation or liveness failed.' }
    foreach ($path in @($asset.Groups['path'].Value, '/relay.svg')) {
        $result = Get-IisProbeResponse -Uri "$base$path"
        if ($result.StatusCode -ne 200 -or !$result.Content) { throw 'An IIS static asset is unavailable.' }
    }
    Write-Information '[INFO] IIS endpoint verification passed' -InformationAction Continue
}

Invoke-InvokeProbeMain @PSBoundParameters
