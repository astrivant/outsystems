<#
.SYNOPSIS
Provision real SQL Server and separate IIS roles, run all live browser tests, then release owned resources.
.PARAMETER ClientPython
Optional Python interpreter with outsystems-client and pytest installed for direct API acceptance.
.PARAMETER Image
Locally built Windows LTSC 2022 IIS image.
.PARAMETER SqlPort
Unused host TCP port for the uniquely named SQL instance.
.PARAMETER GatewayAddress
Loopback IPv4 address for the test-only same-origin browser gateway.
.PARAMETER GatewayPort
Unused loopback TCP port for the browser gateway.
.PARAMETER SqlHostAddress
Optional owned host IPv4 address; default uses the host default-route interface.
.PARAMETER Network
Existing Windows Docker NAT network; its subnet scopes the SQL firewall rule.
.DESCRIPTION
Run from a disposable, elevated Windows Server 2022 host with Chocolatey, Windows
Docker, Node and the locked npm dependencies. Installs the pinned SQL Express engine.
Generated role credentials live in memory and container configuration until cleanup;
this suite uses zero repository, registry, cloud or deployed-database credentials.
#>
[CmdletBinding()]
param(
    [string]$ClientPython = '',
    [string]$Image = 'relay-demo:iis',
    [ValidateRange(1024, 65535)][int]$SqlPort = 14333,
    [string]$GatewayAddress = '127.0.0.1',
    [ValidateRange(1024, 65535)][int]$GatewayPort = 4174,
    [string]$Network = 'nat',
    [string]$SqlHostAddress = ''
)

function Invoke-TestEndToEndMain {
    [CmdletBinding()]
    param(
        [string]$ClientPython = '',
        [string]$Image = 'relay-demo:iis',
        [ValidateRange(1024, 65535)][int]$SqlPort = 14333,
        [string]$GatewayAddress = '127.0.0.1',
        [ValidateRange(1024, 65535)][int]$GatewayPort = 4174,
        [string]$Network = 'nat',
        [string]$SqlHostAddress = ''
    )

    $ErrorActionPreference = 'Stop'
    Import-Module (Join-Path $PSScriptRoot 'Fixture.psm1') -Force
    Import-Module (Join-Path $PSScriptRoot 'Network.psm1') -Force
    $root = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
    Set-Location $root
    $modulePath = $env:PSModulePath
    try {
        $env:PSModulePath = (Join-Path $root 'services/iis/powershell') + [IO.Path]::PathSeparator + $modulePath
        Import-Module OutSystems.SqlBootstrap
    }
    finally { $env:PSModulePath = $modulePath }
    $admin = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $admin.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'An elevated disposable Windows host is required.' }
    $address = [Net.IPAddress]::Parse($GatewayAddress)
    if ($address.AddressFamily -ne 'InterNetwork' -or -not [Net.IPAddress]::IsLoopback($address)) {
        throw 'The test gateway requires a loopback IPv4 address.'
    }
    if ($SqlPort -eq $GatewayPort) { throw 'SQL and gateway ports require separate listeners.' }
    foreach ($port in @($SqlPort, $GatewayPort)) {
        if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { throw 'A requested fixture port is occupied.' }
    }
    $platform = docker info --format '{{.OSType}}'
    if ($LASTEXITCODE -ne 0 -or $platform.Trim() -ne 'windows') { throw 'A running Windows Docker engine is required.' }
    $networkData = docker network inspect $Network --format '{{json .IPAM.Config}}'
    if ($LASTEXITCODE -ne 0) { throw 'The selected Docker network is unavailable.' }
    $nat = @($networkData | ConvertFrom-Json | Where-Object { $_.Gateway -match '^\d+\.\d+\.\d+\.\d+$' })
    if ($nat.Count -ne 1) { throw 'The test requires one IPv4 Docker NAT gateway and subnet.' }
    $sqlAddress = Get-FixtureSqlAddress -HostAddresses @(Get-NetIPAddress -AddressFamily IPv4) `
        -Routes @(Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0') -Override $SqlHostAddress
    Write-Stage 'Owned host SQL interface resolved from the default route or explicit override'
    $directory = Join-Path $root '.cache/iis-e2e'
    $statePath = Join-Path $directory 'state.json'
    if (Test-Path -LiteralPath $statePath) { throw 'An existing fixture journal requires Stop-Fixture.ps1 before another run.' }
    New-Item -ItemType Directory -Path (Join-Path $directory 'evidence') -Force | Out-Null
    $owner = [Guid]::NewGuid().ToString('N')
    $state = [pscustomobject]@{ version = 1; owner = $owner; instance = 'RELAY' + $owner.Substring(0, 8); sqlPort = $SqlPort }
    $state | ConvertTo-Json | Set-Content -LiteralPath $statePath -Encoding UTF8

    # Keep the caller's environment intact while handing generated credentials to Docker by variable name only.
    $keys = @('SQL_SERVER', 'SQL_PASSWORD', 'OUTSYSTEMS_ROLE', 'SQL_MAX_POOL_SIZE',
        'IIS_E2E_STATE', 'IIS_E2E_READ_URL', 'IIS_E2E_WRITE_URL', 'IIS_E2E_GATEWAY_URL')
    $previous = @{}
    foreach ($key in $keys) { $previous[$key] = [Environment]::GetEnvironmentVariable($key) }
    $credentials = @{}
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    $primaryFailure = $null
    $cleanupFailure = $null
    try {
        Write-Stage 'Windows browser-to-IIS-to-SQL e2e fixture started'
        & (Join-Path $PSScriptRoot 'Install-Sql.ps1') -StatePath $statePath
        foreach ($role in @('read', 'write')) {
            $bytes = New-Object byte[] 48
            $random.GetBytes($bytes)
            $credentials[$role] = [Convert]::ToBase64String($bytes) + 'aA1!'
        }
        Invoke-OutSystemsSqlBootstrap -Inputs @{
            SQL_SERVER = 'tcp:127.0.0.1,' + $SqlPort
            SQL_BOOTSTRAP_AUTHENTICATION = 'Integrated'
            SQL_READ_PASSWORD = $credentials['read']
            SQL_WRITE_PASSWORD = $credentials['write']
        } -QueryDirectory (Join-Path $root 'pkg/outsystems/sql')
        # Confine the disposable listener to its owned host interface and NAT peers, including host-source translation.
        New-NetFirewallRule -Name ('relay-e2e-' + $owner) -DisplayName 'Disposable IIS e2e SQL' `
            -Direction Inbound -Action Allow -Protocol TCP -LocalPort $SqlPort -LocalAddress $sqlAddress `
            -RemoteAddress @($nat[0].Subnet, $sqlAddress) | Out-Null

        foreach ($role in @('read', 'write')) {
            [Environment]::SetEnvironmentVariable('SQL_SERVER', ('tcp:' + $sqlAddress + ',' + $SqlPort))
            [Environment]::SetEnvironmentVariable('SQL_PASSWORD', $credentials[$role])
            [Environment]::SetEnvironmentVariable('OUTSYSTEMS_ROLE', $role)
            [Environment]::SetEnvironmentVariable('SQL_MAX_POOL_SIZE', '2')
            $name = 'relay-e2e-' + $owner + '-' + $role
            docker run --detach --name $name --label "relay.e2e.owner=$owner" --isolation=process --network $Network `
                --env SQL_SERVER --env SQL_PASSWORD --env OUTSYSTEMS_ROLE --env SQL_MAX_POOL_SIZE $Image | Out-Null
            if ($LASTEXITCODE -ne 0) { throw 'An owned IIS role failed to start.' }
            $ip = docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' $name
            if ($LASTEXITCODE -ne 0 -or $ip.Trim() -notmatch '^\d+\.\d+\.\d+\.\d+$') { throw 'IIS container IP discovery failed.' }
            $url = 'http://' + $ip.Trim()
            [Environment]::SetEnvironmentVariable(('IIS_E2E_' + $role.ToUpperInvariant() + '_URL'), $url)
            # Prove TCP and authenticated SQL from the same container before attributing failure to IIS.
            docker cp (Join-Path $PSScriptRoot 'SqlProbe.psm1') ($name + ':C:\SqlProbe.psm1')
            if ($LASTEXITCODE -ne 0) { throw 'The owned SQL probe module could not be delivered.' }
            docker cp (Join-Path $PSScriptRoot 'Probe-Sql.ps1') ($name + ':C:\Probe-Sql.ps1')
            if ($LASTEXITCODE -ne 0) { throw 'The owned SQL probe could not be delivered.' }
            docker exec $name powershell -NoLogo -NoProfile -NonInteractive -File C:\Probe-Sql.ps1
            if ($LASTEXITCODE -ne 0) { throw 'The container-to-SQL boundary probe failed.' }
            Write-Stage ('Waiting for SQL-ready IIS role: ' + $role)
            Wait-FixtureEndpoint -Url ($url + '/readyz')
        }
        # Browser processes inherit endpoint coordinates only; passwords leave the child environment now.
        foreach ($key in @('SQL_SERVER', 'SQL_PASSWORD', 'OUTSYSTEMS_ROLE', 'SQL_MAX_POOL_SIZE')) {
            [Environment]::SetEnvironmentVariable($key, $null)
        }
        [Environment]::SetEnvironmentVariable('IIS_E2E_STATE', $statePath)
        [Environment]::SetEnvironmentVariable('IIS_E2E_GATEWAY_URL', ('http://' + $GatewayAddress + ':' + $GatewayPort))
        if ($ClientPython) {
            Write-Stage 'Python client direct API acceptance started'
            & $ClientPython -m pytest tests/client/test_live.py --live-api -q --log-cli-level=INFO
            if ($LASTEXITCODE -ne 0) { throw 'Python client direct API acceptance failed.' }
        }
        Write-Stage 'Actual IIS roles are SQL-ready; starting four serialized browser/viewport projects'
        & npm.cmd run test:iis
        if ($LASTEXITCODE -ne 0) { throw 'The real SQL browser acceptance suite failed.' }
        Write-Stage 'Windows browser-to-IIS-to-SQL e2e suite passed'
    }
    catch { $primaryFailure = $_ }
    finally {
        $random.Dispose()
        $credentials.Clear()
        foreach ($key in $keys) { [Environment]::SetEnvironmentVariable($key, $previous[$key]) }
        try { & (Join-Path $PSScriptRoot 'Stop-Fixture.ps1') -StatePath $statePath }
        catch { $cleanupFailure = $_ }
    }
    if ($null -ne $primaryFailure) {
        if ($null -ne $cleanupFailure) { Write-Stage 'Cleanup also failed; the always-run cleanup step retains its retry.' }
        throw $primaryFailure
    }
    if ($null -ne $cleanupFailure) { throw $cleanupFailure }
}

Invoke-TestEndToEndMain @PSBoundParameters
