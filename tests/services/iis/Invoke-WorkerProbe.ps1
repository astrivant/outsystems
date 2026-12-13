<#
.SYNOPSIS
Inspect actual IIS child processes and their resolved resource settings inside the owned container.
.PARAMETER Address
Literal local listener address.
.PARAMETER Port
IIS listener port.
.PARAMETER Workers
Expected worker ceiling exercised through bounded concurrent HTTP requests.
.PARAMETER ConnectionBudget
Total SQL connection budget shared by those processes.
#>
[CmdletBinding()]
param(
    [string]$Address = '127.0.0.1',
    [ValidateRange(1, 65535)][int]$Port = 80,
    [ValidateRange(1, 64)][int]$Workers = 1,
    [ValidateRange(1, 64)][int]$ConnectionBudget = 8
)

function Invoke-WorkerProbeMain {
    <#
    .SYNOPSIS
    Require actual WAS workers and matching application budgets under concurrent HTTP traffic.
    .PARAMETER Address
    Literal probe interface within the container.
    .PARAMETER Port
    Active listener port.
    .PARAMETER Workers
    Expected process ceiling.
    .PARAMETER ConnectionBudget
    Pod-wide SQL connection ceiling.
    .OUTPUTS
    None. Throws when the running process tree violates its budget or fails to serve through every worker.
    #>
    [CmdletBinding()]
    param([string]$Address, [int]$Port, [int]$Workers, [int]$ConnectionBudget)

    $ErrorActionPreference = 'Stop'
    Add-Type -AssemblyName System.Net.Http
    $url = ([UriBuilder]::new('http', $Address, $Port)).Uri.AbsoluteUri.TrimEnd('/') + '/status'
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.UseProxy = $false
    $handler.MaxConnectionsPerServer = 8
    $client = [Net.Http.HttpClient]::new($handler)
    $client.Timeout = [TimeSpan]::FromSeconds(5)
    $client.DefaultRequestHeaders.ConnectionClose = $true
    $seen = [Collections.Generic.HashSet[int]]::new()
    [Console]::Error.WriteLine('[INFO] IIS child-process verification started')
    try {
        # WAS can start workers on demand; concurrent fresh connections exercise its configured web garden.
        for ($attempt = 0; $attempt -lt 20; $attempt++) {
            $requests = @(1..8 | ForEach-Object { $client.GetStringAsync($url) })
            foreach ($request in $requests) {
                $status = $request.GetAwaiter().GetResult() | ConvertFrom-Json
                if ($status.runtimeConfigured -ne $true -or $status.workerProcesses -ne $Workers -or $status.sqlPoolPerProcess -lt 1 -or
                    $status.sqlPoolPerProcess * $Workers -gt $ConnectionBudget -or
                    $status.sqlPodConnectionBudget -ne $ConnectionBudget -or $status.configuredCpuMillicores -ne 2000) {
                    [Console]::Error.WriteLine('[INFO] IIS budget mismatch: configured=' + $status.runtimeConfigured +
                        ' workers=' + $status.workerProcesses + ' pool_per_process=' + $status.sqlPoolPerProcess +
                        ' pod_sql=' + $status.sqlPodConnectionBudget + ' cpu_millicores=' + $status.configuredCpuMillicores +
                        ' clr_processors=' + $status.clrReportedProcessors)
                    throw 'The IIS application differs from its resolved resource contract.'
                }
                $null = $seen.Add([int]$status.processId)
            }
            $children = @(Get-Process -Name w3wp -ErrorAction SilentlyContinue)
            if ($children.Count -gt $Workers) { throw 'WAS exceeded the configured worker ceiling.' }
            if ($children.Count -eq $Workers -and $seen.Count -eq $Workers) {
                foreach ($child in $children) {
                    if (-not $seen.Contains($child.Id)) { throw 'An active IIS worker has yet to serve the probe.' }
                }
                [Console]::Error.WriteLine('[INFO] IIS child-process verification passed: workers=' + $Workers +
                    ' sql_budget=' + $ConnectionBudget + ' cpu_millicores=2000')
                return
            }
            if ($attempt -lt 19) { Start-Sleep -Milliseconds 250 }
        }
        throw 'WAS failed to serve through the expected bounded worker-process count.'
    }
    finally { $client.Dispose() }
}

Invoke-WorkerProbeMain -Address $Address -Port $Port -Workers $Workers -ConnectionBudget $ConnectionBudget
