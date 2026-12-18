using module OutSystems.Environment

# Resolve a bounded IIS process tree from explicit CPU, memory and total SQL budgets.
class IisWorkerConfiguration {
    [int] $Processes
    [int] $ConnectionsPerProcess
    [int] $PodConnectionBudget
    [int] $CpuLimitMillicores
    [long] $PrivateMemoryKiB

    # Source::hashtable, AvailableProcessors::int -> configuration; leaves caller-owned data unchanged.
    IisWorkerConfiguration([hashtable] $source, [int] $availableProcessors) {
        if ($availableProcessors -lt 1) { throw [ArgumentException]::new('Available processor count must be positive.') }
        $mode = [string]$source['IIS_WORKER_PROCESSES']
        if ([string]::IsNullOrWhiteSpace($mode)) { $mode = '1' }
        $ceiling = [IisWorkerConfiguration]::Integer($source, 'IIS_MAX_WORKER_PROCESSES', 64, 1, 64)
        $this.CpuLimitMillicores = [IisWorkerConfiguration]::Integer($source, 'IIS_CPU_LIMIT_MILLICORES', ($availableProcessors * 1000), 1, [int]::MaxValue)
        $cpuWorkers = [Math]::Min($availableProcessors, [Math]::Ceiling($this.CpuLimitMillicores / 1000.0))
        $maximum = [Math]::Min($ceiling, $cpuWorkers)
        $reserve = [IisWorkerConfiguration]::Integer($source, 'IIS_MEMORY_RESERVE_PERCENT', 25, 0, 90)
        $minimumMemory = [IisWorkerConfiguration]::Integer($source, 'IIS_MIN_WORKER_MEMORY_MIB', 256, 1, 65536)
        $memoryText = [string]$source['IIS_MEMORY_LIMIT_BYTES']
        $memory = [long]0
        if (-not [string]::IsNullOrWhiteSpace($memoryText)) {
            if (-not [long]::TryParse($memoryText, [ref]$memory) -or $memory -le 0) {
                throw [ArgumentException]::new('IIS_MEMORY_LIMIT_BYTES requires a positive byte count.')
            }
            $memoryWorkers = [Math]::Floor(([decimal]$memory * (100 - $reserve)) / (100 * $minimumMemory * 1048576))
            if ($memoryWorkers -lt 1) { throw [ArgumentException]::new('The pod memory budget falls below one configured worker allocation.') }
            $maximum = [Math]::Min($maximum, $memoryWorkers)
        }
        $hasPodBudget = -not [string]::IsNullOrWhiteSpace([string]$source['SQL_POD_CONNECTION_LIMIT'])
        $budget = [IisWorkerConfiguration]::Integer($source, 'SQL_POD_CONNECTION_LIMIT', 8, 1, 64)
        if ($hasPodBudget) { $maximum = [Math]::Min($maximum, $budget) }
        if ($mode -eq 'auto') { $this.Processes = [int]$maximum }
        else {
            $chosen = 0
            if (-not [int]::TryParse($mode, [ref]$chosen) -or $chosen -lt 1 -or $chosen -gt $maximum) {
                throw [ArgumentException]::new('IIS_WORKER_PROCESSES exceeds the effective CPU, memory, process or SQL budget.')
            }
            $this.Processes = $chosen
        }
        if ($this.Processes -gt 1 -and -not $hasPodBudget) {
            throw [ArgumentException]::new('Multiple IIS workers require SQL_POD_CONNECTION_LIMIT.')
        }
        if ($hasPodBudget) {
            $this.PodConnectionBudget = $budget
            $this.ConnectionsPerProcess = [int][Math]::Floor($budget / $this.Processes)
        }
        else {
            $this.ConnectionsPerProcess = [IisWorkerConfiguration]::Integer($source, 'SQL_MAX_POOL_SIZE', 8, 1, 64)
            $this.PodConnectionBudget = $this.ConnectionsPerProcess
        }
        if ($memory -gt 0) {
            $this.PrivateMemoryKiB = [long][Math]::Floor(([decimal]$memory * (100 - $reserve)) / (100 * 1024 * $this.Processes))
            if ($this.PrivateMemoryKiB -lt 1 -or $this.PrivateMemoryKiB -gt [uint32]::MaxValue) {
                throw [ArgumentException]::new('The per-worker memory watermark exceeds the IIS setting domain.')
            }
        }
    }

    # Source::hashtable, Name::string, Default::int, Minimum::int, Maximum::int -> bounded integer.
    static [int] Integer([hashtable] $source, [string] $name, [int] $defaultValue, [int] $minimum, [int] $maximum) {
        $text = [string]$source[$name]
        if ([string]::IsNullOrWhiteSpace($text)) { return $defaultValue }
        $number = 0
        if (-not [int]::TryParse($text, [ref]$number) -or $number -lt $minimum -or $number -gt $maximum) {
            throw [ArgumentException]::new('Worker budget input is outside its supported range: ' + $name)
        }
        return $number
    }

    # ret::IisWorkerConfiguration; resolve selected environment and CLR CPU observations once at startup.
    static [IisWorkerConfiguration] FromEnvironment() {
        $snapshot = [ProcessEnvironment]::Read(@('IIS_WORKER_PROCESSES', 'IIS_MAX_WORKER_PROCESSES',
            'IIS_CPU_LIMIT_MILLICORES', 'IIS_MEMORY_LIMIT_BYTES', 'IIS_MEMORY_RESERVE_PERCENT', 'IIS_MIN_WORKER_MEMORY_MIB',
            'SQL_POD_CONNECTION_LIMIT', 'SQL_MAX_POOL_SIZE'))
        return [IisWorkerConfiguration]::new($snapshot, [Environment]::ProcessorCount)
    }
}
