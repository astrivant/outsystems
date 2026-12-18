<#
.SYNOPSIS
Control or inspect only the uniquely owned SQL test instance using Windows integrated authentication.
.PARAMETER StatePath
Credential-free fixture journal created by the harness.
.PARAMETER Action
Reset synthetic rows, read persisted effects, check effective grants, or pause/resume the engine.
.DESCRIPTION
Snapshot JSON goes to stdout. INFO diagnostics go to stderr; -Verbose enables extra diagnostics.
Every data operation verifies the connected instance identity before executing repository-owned SQL.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$StatePath,
    [Parameter(Mandatory)][ValidateSet('reset', 'snapshot', 'permissions', 'pause', 'resume')][string]$Action
)

function Invoke-InvokeSqlMain {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)][string]$StatePath,
        [Parameter(Mandatory)][ValidateSet('reset', 'snapshot', 'permissions', 'pause', 'resume')][string]$Action
    )

    $ErrorActionPreference = 'Stop'
    Import-Module (Join-Path $PSScriptRoot 'Fixture.psm1') -Force
    $state = Get-FixtureState -Path $StatePath
    $serviceName = 'MSSQL$' + $state.instance
    Write-Stage ('SQL fixture operation started: action=' + $Action)
    if ($Action -eq 'pause') {
        Stop-Service -Name $serviceName -Force
        (Get-Service -Name $serviceName).WaitForStatus('Stopped', [TimeSpan]::FromSeconds(15))
    }
    else {
        # A previous worker interruption can leave SQL paused; reset explicitly recovers that state.
        if ($Action -in @('resume', 'reset')) {
            Start-Service -Name $serviceName
            (Get-Service -Name $serviceName).WaitForStatus('Running', [TimeSpan]::FromSeconds(30))
            Wait-FixtureDatabase -State $state
        }
        if ($Action -ne 'resume') {
            $connection = Open-FixtureDatabase -State $state
            try {
                $path = Join-Path $PSScriptRoot ('sql/' + $Action + '.sql')
                if ($Action -eq 'snapshot') {
                    [Console]::Out.WriteLine([string](Invoke-FixtureQuery -Connection $connection -Path $path -Scalar))
                }
                else { Invoke-FixtureQuery -Connection $connection -Path $path }
            }
            finally { $connection.Dispose() }
        }
    }
    Write-Stage ('SQL fixture operation completed: action=' + $Action)
}

Invoke-InvokeSqlMain @PSBoundParameters
