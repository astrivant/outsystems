<#
.SYNOPSIS
Exercise and remove a disposable IIS service container on a Windows Docker host.
.PARAMETER Image
Locally built service image; defaults to the repository's IIS smoke-test tag.
.PARAMETER Address
Address selected by the in-container HTTP probe; defaults to loopback.
.PARAMETER Port
IIS listener port passed to the service and its in-container probe.
.PARAMETER WorkerProcesses
Select the single- or two-process baseline under the same two-CPU, 2 GiB container budget.
.PARAMETER Automatic
Resolve the selected worker count from the container CPU and memory inputs.
.PARAMETER StartupTimeoutSeconds
Maximum elapsed time allowed for the cold IIS startup endpoint.
.DESCRIPTION
Requires a running Windows Docker daemon with LTSC 2022 process-isolation support.
Verbose output is available through the native -Verbose switch. Test-EndToEnd.ps1
adds real SQL acceptance; the GKE deployment separately verifies mixed-OS networking.
#>
[CmdletBinding()]
param(
    [string]$Image = 'relay-demo:iis',
    [string]$Address = '127.0.0.1',
    [ValidateRange(1, 65535)][int]$Port = 80,
    [ValidateRange(1, 2)][int]$WorkerProcesses = 1,
    [switch]$Automatic,
    [ValidateRange(30, 180)][int]$StartupTimeoutSeconds = 120
)

function Invoke-TestServiceMain {
    [CmdletBinding()]
    param(
        [string]$Image = 'relay-demo:iis',
        [string]$Address = '127.0.0.1',
        [ValidateRange(1, 65535)][int]$Port = 80,
        [ValidateRange(1, 2)][int]$WorkerProcesses = 1,
        [switch]$Automatic,
        [ValidateRange(30, 180)][int]$StartupTimeoutSeconds = 120
    )

    $ErrorActionPreference = 'Stop'
    $PSNativeCommandUseErrorActionPreference = $false
    $platform = docker info --format '{{.OSType}}'
    if ($LASTEXITCODE -ne 0 -or $platform.Trim() -ne 'windows') { throw 'A Windows Docker daemon is required.' }
    $mode = if ($Automatic) { 'auto' } else { [string]$WorkerProcesses }
    $name = 'relay-iis-test-' + [Guid]::NewGuid().ToString('N')
    Write-Information '[INFO] Windows service verification started' -InformationAction Continue
    try {
        [Console]::Error.WriteLine('[INFO] IIS container startup requested: worker_mode=' + $mode)
        docker run --detach --name $name --isolation=process --cpu-count 2 --memory 2g --workdir C:\Windows\Temp `
            --env "IIS_PORT=$Port" --env "IIS_WORKER_PROCESSES=$mode" --env IIS_CPU_LIMIT_MILLICORES=2000 `
            --env IIS_MEMORY_LIMIT_BYTES=2147483648 --env SQL_POD_CONNECTION_LIMIT=8 $Image | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'IIS container startup failed.' }
        [Console]::Error.WriteLine('[INFO] IIS endpoint probe transfer started')
        docker cp (Join-Path $PSScriptRoot 'Invoke-Probe.ps1') "${name}:C:\Invoke-Probe.ps1"
        if ($LASTEXITCODE -ne 0) { throw 'IIS probe transfer failed.' }
        [Console]::Error.WriteLine('[INFO] IIS endpoint probe started')
        docker exec $name powershell.exe -NoProfile -NonInteractive -File C:\Invoke-Probe.ps1 -Address $Address -Port $Port -StartupTimeoutSeconds $StartupTimeoutSeconds
        if ($LASTEXITCODE -ne 0) { throw 'IIS endpoint verification failed.' }
        [Console]::Error.WriteLine('[INFO] IIS worker probe transfer started')
        docker cp (Join-Path $PSScriptRoot 'Invoke-WorkerProbe.ps1') "${name}:C:\Invoke-WorkerProbe.ps1"
        if ($LASTEXITCODE -ne 0) { throw 'IIS worker probe transfer failed.' }
        [Console]::Error.WriteLine('[INFO] IIS worker probe started')
        docker exec $name powershell.exe -NoProfile -NonInteractive -File C:\Invoke-WorkerProbe.ps1 `
            -Address $Address -Port $Port -Workers $WorkerProcesses -ConnectionBudget 8
        if ($LASTEXITCODE -ne 0) { throw 'IIS child-process verification failed.' }
        Write-Information '[INFO] Windows service verification passed'  -InformationAction Continue
    }
    finally {
        [Console]::Error.WriteLine('[INFO] IIS container cleanup started')
        try { docker logs --timestamps --tail 100 $name }
        finally { docker rm --force $name | Out-Null }
        if ($LASTEXITCODE -ne 0) { throw 'Owned Windows container cleanup failed.' }
        Write-Information '[INFO] Windows service cleanup completed' -InformationAction Continue
    }
}

Invoke-TestServiceMain @PSBoundParameters
