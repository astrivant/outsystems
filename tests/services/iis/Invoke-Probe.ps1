<#
.SYNOPSIS
Probe the IIS storefront, static assets and handler liveness inside its Windows container.
.PARAMETER Address
Literal listener address from within the container; defaults to loopback.
.PARAMETER Port
Configured IIS listener port; defaults to the service's standard listener.
.PARAMETER StartupTimeoutSeconds
Bounded cold-start budget before the shorter storefront and asset probes.
#>
[CmdletBinding()]
param(
    [string]$Address = '127.0.0.1',
    [ValidateRange(1, 65535)][int]$Port = 80,
    [ValidateRange(30, 180)][int]$StartupTimeoutSeconds = 120
)

function Get-IisProbeResponse {
    <#
    .SYNOPSIS
    Fetch one startup endpoint with bounded transient retries and fail permanent errors immediately.
    .PARAMETER Uri
    Local container endpoint to fetch; response bodies and failure payloads stay out of diagnostics.
    .PARAMETER Attempts
    Hard request-count ceiling even when transport failures return immediately.
    .PARAMETER DeadlineSeconds
    Monotonic total budget including requests and exponential waits.
    .OUTPUTS
    System.Object. Successful native web response; throws the final transport or HTTP failure.
    #>
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][uri]$Uri,
        [ValidateRange(1, 30)][int]$Attempts = 5,
        [ValidateRange(1, 180)][int]$DeadlineSeconds = 30
    )

    $clock = [Diagnostics.Stopwatch]::StartNew()
    for ($attempt = 0; $attempt -lt $Attempts; $attempt++) {
        $remaining = $DeadlineSeconds - $clock.Elapsed.TotalSeconds
        if ($remaining -lt 1) { throw 'The owned IIS endpoint missed its startup budget.' }
        $requestSeconds = [int][Math]::Floor([Math]::Min(5, $remaining))
        try { return Invoke-WebRequest -UseBasicParsing -TimeoutSec $requestSeconds -Uri $Uri }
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
            if (-not $retry -or ($attempt + 1) -ge $Attempts) { throw }
            [Console]::Error.WriteLine('[INFO] IIS startup endpoint retry: path=' + $Uri.AbsolutePath + ' attempt=' + ($attempt + 1))
            $remaining = $DeadlineSeconds - $clock.Elapsed.TotalSeconds
            if ($remaining -le 0) { throw }
            $delay = [Math]::Min($remaining, [Math]::Min(4, [Math]::Pow(2, $attempt)))
            Start-Sleep -Milliseconds ([int][Math]::Floor(1000 * $delay))
        }
    }
}

function Invoke-InvokeProbeMain {
    [CmdletBinding()]
    param(
        [string]$Address = '127.0.0.1',
        [ValidateRange(1, 65535)][int]$Port = 80,
        [ValidateRange(30, 180)][int]$StartupTimeoutSeconds = 120
    )

    $ErrorActionPreference = 'Stop'
    $base = ([System.UriBuilder]::new('http', $Address, $Port)).Uri.AbsoluteUri.TrimEnd('/')
    Write-Information '[INFO] IIS endpoint verification started' -InformationAction Continue
    # Startup admission precedes storefront checks so cold workers receive their resolved resource budgets.
    $startup = Get-IisProbeResponse -Uri "$base/startupz" -Attempts 30 -DeadlineSeconds $StartupTimeoutSeconds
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
