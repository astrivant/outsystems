using module OutSystems.IisConfiguration
using module OutSystems.WorkerConfiguration

<#
.SYNOPSIS
Configure a bounded IIS worker pool and preserve the upstream ServiceMonitor exit status.
.PARAMETER ServiceMonitorPath
Installed Windows service monitor executable; override for an isolated process fixture.
.DESCRIPTION
IIS_IP_ADDRESS and IIS_PORT configure the typed listener once at startup.
The runner owns the native process handle, streams its inherited output and returns
its actual exit code. INFO goes to stderr; -Verbose enables native diagnostics.
#>
[CmdletBinding()]
param([string]$ServiceMonitorPath = 'C:\ServiceMonitor.exe')

function Invoke-IisMain {
    <#
    .SYNOPSIS
    Apply the validated listener and bounded worker settings before starting ServiceMonitor.
    .PARAMETER ServiceMonitorPath
    String path to the selected monitor executable.
    .OUTPUTS
    System.Int32. Native process exit status after its owned handle is closed.
    #>
    [CmdletBinding()]
    [OutputType([int])]
    param([string]$ServiceMonitorPath)

    $ErrorActionPreference = 'Stop'
    [Console]::Error.WriteLine('[INFO] IIS resource discovery started')
    $configuration = [IisListenerConfiguration]::FromEnvironment()
    $workers = [IisWorkerConfiguration]::FromEnvironment()
    [Console]::Error.WriteLine('[INFO] IIS native configuration started')
    Import-Module WebAdministration
    $binding = Get-WebBinding -Name 'Default Web Site' -Protocol http
    Set-WebBinding -Name 'Default Web Site' -BindingInformation $binding.bindingInformation `
        -PropertyName bindingInformation -Value $configuration.Binding()

    # WAS owns child worker processes; each receives a fraction of the same pod SQL budget.
    Set-ItemProperty 'IIS:\AppPools\DefaultAppPool' -Name queueLength -Value 128
    Set-ItemProperty 'IIS:\AppPools\DefaultAppPool' -Name processModel.maxProcesses -Value $workers.Processes
    Set-ItemProperty 'IIS:\AppPools\DefaultAppPool' -Name processModel.shutdownTimeLimit -Value ([TimeSpan]::FromSeconds(30))
    Set-ItemProperty 'IIS:\AppPools\DefaultAppPool' -Name recycling.disallowOverlappingRotation -Value $true
    Set-ItemProperty 'IIS:\AppPools\DefaultAppPool' -Name cpu.smpAffinitized -Value $false
    Set-ItemProperty 'IIS:\AppPools\DefaultAppPool' -Name recycling.periodicRestart.privateMemory -Value $workers.PrivateMemoryKiB
    [Environment]::SetEnvironmentVariable('SQL_MAX_POOL_SIZE', [string]$workers.ConnectionsPerProcess)
    [Environment]::SetEnvironmentVariable('IIS_WORKER_PROCESSES_EFFECTIVE', [string]$workers.Processes)
    [Environment]::SetEnvironmentVariable('IIS_SQL_POD_CONNECTION_BUDGET', [string]$workers.PodConnectionBudget)
    [Environment]::SetEnvironmentVariable('IIS_CPU_LIMIT_MILLICORES', [string]$workers.CpuLimitMillicores)
    [Console]::Error.WriteLine('[INFO] IIS worker budget accepted: processes=' + $workers.Processes +
        ' cpu_millicores=' + $workers.CpuLimitMillicores + ' sql_per_process=' + $workers.ConnectionsPerProcess +
        ' private_memory_kib=' + $workers.PrivateMemoryKiB)
    [Console]::Error.WriteLine('[INFO] IIS service monitor starting')
    $monitor = [Diagnostics.Process]::Start($ServiceMonitorPath, 'w3svc')
    try {
        [Console]::Error.WriteLine('[INFO] IIS service monitor started')
        $monitor.WaitForExit()
        [Console]::Error.WriteLine('[INFO] IIS service monitor exited: status=' + $monitor.ExitCode)
        return $monitor.ExitCode
    }
    finally { $monitor.Dispose() }
}

exit (Invoke-IisMain -ServiceMonitorPath $ServiceMonitorPath)
