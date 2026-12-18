<#
.SYNOPSIS
Idempotently stop only the containers, SQL service and firewall rule owned by the test journal.
.PARAMETER StatePath
Credential-free state file from Test-EndToEnd.ps1; a missing journal is already clean.
.DESCRIPTION
The disposable runner retains its stopped SQL installation until VM disposal. A separate
always-run CI step invokes this boundary after failures or cancellation. Container logs
contain only synthetic fixture traffic and remain in the ignored evidence directory.
#>
[CmdletBinding()]
param([string]$StatePath = (Join-Path $PSScriptRoot '../../../.cache/iis-e2e/state.json'))

function Invoke-StopFixtureMain {
    [CmdletBinding()]
    param([string]$StatePath = (Join-Path $PSScriptRoot '../../../.cache/iis-e2e/state.json'))

    $ErrorActionPreference = 'Stop'
    Import-Module (Join-Path $PSScriptRoot 'Fixture.psm1') -Force
    if (-not (Test-Path -LiteralPath $StatePath)) { Write-Stage 'IIS e2e fixture is already clean'; return }
    $state = Get-FixtureState -Path $StatePath
    $evidence = Join-Path (Split-Path -Parent $StatePath) 'evidence'
    New-Item -ItemType Directory -Path $evidence -Force | Out-Null
    $failures = @()
    foreach ($role in @('read', 'write')) {
        $name = 'relay-e2e-' + $state.owner + '-' + $role
        try {
            $existing = docker ps --all --filter ("name=^/" + $name + '$') --format '{{.ID}}'
            if ($LASTEXITCODE -ne 0) { $failures += 'The Windows Docker API is unavailable during cleanup.'; continue }
            if ([string]::IsNullOrWhiteSpace($existing)) { continue }
            # JSON avoids embedded native-command quotes on Windows PowerShell 5.1.
            $labelJson = docker inspect --format '{{json .Config.Labels}}' $name 2>$null
            if ($LASTEXITCODE -eq 0) {
                $label = ($labelJson | ConvertFrom-Json).'relay.e2e.owner'
                if ([string]$label -cne $state.owner) { $failures += 'A container ownership label differs from the journal.'; continue }
                # Native stderr is useful failure evidence; collecting it must preserve subsequent cleanup.
                & { $ErrorActionPreference = 'Continue'; docker logs --tail 100 $name 2>&1 } |
                    Out-File -LiteralPath (Join-Path $evidence ($role + '.log')) -Encoding UTF8
                docker rm --force $name | Out-Null
                if ($LASTEXITCODE -ne 0) { $failures += 'An owned IIS container remained after removal.' }
            }
        }
        catch { $failures += ('Owned IIS cleanup failed for role ' + $role + ' (' + $_.Exception.GetType().Name + ').') }
    }
    try {
        $service = Get-Service -Name ('MSSQL$' + $state.instance) -ErrorAction SilentlyContinue
        if ($service -and $service.Status -ne 'Stopped') {
            Stop-Service -Name $service.Name -Force
            $service.WaitForStatus('Stopped', [TimeSpan]::FromSeconds(30))
        }
    }
    catch { $failures += 'The owned SQL service failed to stop.' }
    try {
        Get-NetFirewallRule -Name ('relay-e2e-' + $state.owner) -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    }
    catch { $failures += 'The owned SQL firewall rule failed to clear.' }
    if ($failures.Count -gt 0) { throw ($failures -join ' ') }
    Remove-Item -LiteralPath $StatePath -Force
    Write-Stage 'IIS containers removed; owned SQL service stopped and firewall rule removed'
}

Invoke-StopFixtureMain @PSBoundParameters
