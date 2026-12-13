<#
.SYNOPSIS
Exercise and remove a disposable IIS service container on a Windows Docker host.
.PARAMETER Image
Locally built service image; defaults to the repository's IIS smoke-test tag.
.PARAMETER Address
Address selected by the in-container HTTP probe; defaults to loopback.
.PARAMETER Port
IIS listener port passed to the service and its in-container probe.
.DESCRIPTION
Requires a running Windows Docker daemon with LTSC 2022 process-isolation support.
Verbose output is available through the native -Verbose switch. Test-EndToEnd.ps1
adds real SQL acceptance; the deployed lab separately verifies mixed-OS networking.
#>
[CmdletBinding()]
param(
    [string]$Image = 'relay-demo:iis',
    [string]$Address = '127.0.0.1',
    [ValidateRange(1, 65535)][int]$Port = 80
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$platform = docker info --format '{{.OSType}}'
if ($LASTEXITCODE -ne 0 -or $platform.Trim() -ne 'windows') { throw 'A Windows Docker daemon is required.' }
$name = 'relay-iis-test-' + [Guid]::NewGuid().ToString('N')
Write-Information '[INFO] Windows service verification started' -InformationAction Continue
try {
    docker run --detach --name $name --isolation=process --env "IIS_PORT=$Port" $Image | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'IIS container startup failed.' }
    Write-Verbose 'Copying the repository-owned endpoint probe into the disposable container.'
    docker cp (Join-Path $PSScriptRoot 'Invoke-Probe.ps1') "${name}:C:\Invoke-Probe.ps1"
    if ($LASTEXITCODE -ne 0) { throw 'IIS probe transfer failed.' }
    docker exec $name powershell.exe -NoProfile -NonInteractive -File C:\Invoke-Probe.ps1 -Address $Address -Port $Port
    if ($LASTEXITCODE -ne 0) { throw 'IIS endpoint verification failed.' }
    Write-Information '[INFO] Windows service verification passed' -InformationAction Continue
}
finally {
    docker logs --tail 100 $name
    docker rm --force $name | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Owned Windows container cleanup failed.' }
    Write-Information '[INFO] Windows service cleanup completed' -InformationAction Continue
}
