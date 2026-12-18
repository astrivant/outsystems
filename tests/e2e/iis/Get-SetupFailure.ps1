<#
.SYNOPSIS
Retain bounded SQL installer diagnostics before fixture cleanup.
.PARAMETER StatePath
Credential-free journal identifying this run's SQL instance.
.DESCRIPTION
Runs during installation failure, before application credentials are generated.
Retains filtered setup/engine failures and sector-size evidence, excluding whole
configuration files, connection strings, credential lines and full machine inventories.
#>
[CmdletBinding()]
param([Parameter(Mandatory)][string]$StatePath)

function Invoke-GetSetupFailureMain {
    [CmdletBinding()]
    param([Parameter(Mandatory)][string]$StatePath)

    $ErrorActionPreference = 'Stop'
    Import-Module (Join-Path $PSScriptRoot 'Fixture.psm1') -Force
    $state = Get-FixtureState -Path $StatePath
    $principal = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $evidence = Join-Path (Split-Path -Parent $StatePath) 'evidence'
    New-Item -ItemType Directory -Path $evidence -Force | Out-Null
    $lines = @()
    foreach ($drive in @('C:', 'D:')) {
        if (Test-Path ($drive + '\')) {
            $sectors = fsutil fsinfo sectorinfo $drive 2>$null
            $lines += @($sectors | Where-Object { $_ -match '^\s*(LogicalBytesPerSector|PhysicalBytesPerSectorForAtomicity|PhysicalBytesPerSectorForPerformance|FileSystemEffectivePhysicalBytesPerSectorForAtomicity)\s*:' } |
                ForEach-Object { $drive + ' ' + $_.Trim() })
        }
    }
    $instanceRoot = 'C:\Program Files\Microsoft SQL Server'
    if ($state.PSObject.Properties.Name -contains 'sqlRoot') { $instanceRoot = $state.sqlRoot }
    $paths = @(
        'C:\Program Files\Microsoft SQL Server\160\Setup Bootstrap\Log\Summary.txt',
        ($instanceRoot + '\MSSQL16.' + $state.instance + '\MSSQL\Log\ERRORLOG')
    )
    foreach ($path in $paths) {
        if (Test-Path -LiteralPath $path) {
            $lines += @(Get-Content -LiteralPath $path -Tail 300 | Where-Object {
                $_ -match '(?i)error|failed|sector|denied|startup|memory|tempdb|master|model'
            } | Where-Object { $_ -notmatch '(?i)password|pwd\s*=|token|secret|connection.?string|configurationfile' })
        }
    }
    $clean = @($lines | Select-Object -Last 100 | ForEach-Object {
        $line = $_.Replace($principal, '<runner>') -replace '[A-Za-z]:[\\/][^\s,;]+', '<path>'
        $line = $line -replace '\b(?:\d{1,3}\.){3}\d{1,3}\b', '<address>'
        $line.Substring(0, [Math]::Min(500, $line.Length))
    })
    $clean | Set-Content -LiteralPath (Join-Path $evidence 'sql-setup.log') -Encoding UTF8
    foreach ($line in $clean) { [Console]::Error.WriteLine('[SQL SETUP] ' + $line) }
    Write-Stage 'Filtered SQL installation diagnostics captured'
}

Invoke-GetSetupFailureMain @PSBoundParameters
