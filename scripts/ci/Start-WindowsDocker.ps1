<#
.SYNOPSIS
Start the hosted runner's existing Docker service and require a Windows daemon.
.DESCRIPTION
Uses the runner-image maintainer's service-start remedy for issue 13729. A bounded
probe allows its named pipe to become available before either verification or
private publication. Requires the installed docker service and administrator
rights on the ephemeral runner; changes no container or credential configuration.
#>
[CmdletBinding()]
param()

function Invoke-StartWindowsDockerMain {
    [CmdletBinding()]
    param()

    $ErrorActionPreference = 'Stop'
    $PSNativeCommandUseErrorActionPreference = $false
    Write-Information '[INFO] Windows Docker readiness started' -InformationAction Continue
    $service = Get-Service -Name docker -ErrorAction Stop

    # The runner can boot with Docker stopped after its initial HNS setup fails.
    if ($service.Status -ne 'Running') {
        Write-Information '[INFO] Starting the existing Docker service' -InformationAction Continue
        Start-Service -Name docker -ErrorAction Stop
        $service.WaitForStatus('Running', [TimeSpan]::FromSeconds(30))
    }

    # Service state precedes named-pipe readiness; require the API rather than a delay alone.
    for ($attempt = 0; $attempt -lt 6; $attempt++) {
        $platform = docker info --format '{{.OSType}}' 2>$null
        if ($LASTEXITCODE -eq 0) {
            if ($platform.Trim() -ne 'windows') { throw 'The Docker API must serve Windows containers.' }
            Write-Information '[INFO] Windows Docker API ready' -InformationAction Continue
            exit 0
        }
        if ($attempt -lt 5) {
            $delay = [Math]::Min(8, [Math]::Pow(2, $attempt))
            Write-Information "[INFO] Docker API pending: attempt=$($attempt + 1) delay_seconds=$delay" -InformationAction Continue
            Start-Sleep -Seconds $delay
        }
    }
    throw 'The Windows Docker API remained unavailable after six bounded probes.'
}

Invoke-StartWindowsDockerMain @PSBoundParameters
