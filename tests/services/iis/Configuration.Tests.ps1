using module ../../../services/iis/powershell/IisConfiguration.psm1
using module ../../../services/iis/powershell/WorkerConfiguration.psm1
using module ../../../services/iis/powershell/SqlConfiguration.psm1

Describe 'Typed IIS listener configuration' {
    It 'preserves defaults and brackets literal IPv6 listeners' {
        [IisListenerConfiguration]::new(@{}).Binding() | Should -Be '*:80:'
        [IisListenerConfiguration]::new(@{ IIS_IP_ADDRESS = '::1'; IIS_PORT = '8081' }).Binding() | Should -Be '[::1]:8081:'
    }
    It 'rejects invalid addresses and listener ranges' {
        { [IisListenerConfiguration]::new(@{ IIS_IP_ADDRESS = 'example.invalid' }) } | Should -Throw
        { [IisListenerConfiguration]::new(@{ IIS_PORT = '65536' }) } | Should -Throw
        { [IisListenerConfiguration]::new(@{ IIS_PORT = 'invalid' }) } | Should -Throw
    }
}

Describe 'Typed SQL bootstrap configuration' {
    It 'rejects missing inputs before opening a SQL connection' {
        { [SqlBootstrapConfiguration]::new(@{}) } | Should -Throw '*SQL_SERVER*'
    }
    It 'copies caller input and keeps credentials out of its representation' {
        $source = @{ SQL_SERVER = 'localhost'; SQL_ADMIN_PASSWORD = 'synthetic-admin';
            SQL_READ_PASSWORD = ('a' * 48); SQL_WRITE_PASSWORD = ('b' * 48) }
        $configuration = [SqlBootstrapConfiguration]::new($source)
        $source['SQL_SERVER'] = 'changed.invalid'
        $builder = $configuration.ConnectionSettings()
        try {
            $builder['Data Source'] | Should -Be 'localhost'
            $builder.Encrypt | Should -BeTrue
            $configuration.ToString() | Should -Be 'SqlBootstrapConfiguration [redacted]'
        }
        finally { $builder.Clear(); $configuration.Dispose() }
    }
    It 'supports explicit integrated bootstrap without enabling sa' {
        $configuration = [SqlBootstrapConfiguration]::new(@{ SQL_SERVER = 'localhost';
            SQL_BOOTSTRAP_AUTHENTICATION = 'Integrated'; SQL_READ_PASSWORD = ('a' * 48); SQL_WRITE_PASSWORD = ('b' * 48) })
        $builder = $configuration.ConnectionSettings()
        try {
            $builder['Integrated Security'] | Should -BeTrue
            $builder['User ID'] | Should -Be ''
        }
        finally { $builder.Clear(); $configuration.Dispose() }
    }
    It 'rejects invalid role credential lengths' {
        { [SqlBootstrapConfiguration]::new(@{ SQL_SERVER = 'localhost'; SQL_ADMIN_PASSWORD = 'synthetic-admin';
            SQL_READ_PASSWORD = 'short'; SQL_WRITE_PASSWORD = ('b' * 48) }) } | Should -Throw '*32-128*'
    }
}


Describe 'IIS worker resource budgets' {
    It 'uses two CPU workers without multiplying the pod SQL budget' {
        $workers = [IisWorkerConfiguration]::new(@{ IIS_WORKER_PROCESSES = 'auto'; IIS_MAX_WORKER_PROCESSES = '4';
            IIS_CPU_LIMIT_MILLICORES = '2000'; IIS_MEMORY_LIMIT_BYTES = '2147483648'; SQL_POD_CONNECTION_LIMIT = '8' }, 8)
        $workers.Processes | Should -Be 2
        $workers.ConnectionsPerProcess | Should -Be 4
        $workers.PrivateMemoryKiB | Should -Be 786432
    }
    It 'scales beyond two workers while conserving an indivisible SQL budget' {
        $workers = [IisWorkerConfiguration]::new(@{ IIS_WORKER_PROCESSES = 'auto'; IIS_CPU_LIMIT_MILLICORES = '8000';
            IIS_MEMORY_LIMIT_BYTES = '8589934592'; SQL_POD_CONNECTION_LIMIT = '13' }, 16)
        $workers.Processes | Should -Be 8
        ($workers.ConnectionsPerProcess * $workers.Processes) | Should -BeLessOrEqual 13
        ($workers.PrivateMemoryKiB * 1024 * $workers.Processes) | Should -BeLessOrEqual (8589934592 * 0.75)
    }
    It 'bounds workers by fractional CPU, the host and the SQL budget' {
        [IisWorkerConfiguration]::new(@{ IIS_WORKER_PROCESSES = 'auto'; IIS_CPU_LIMIT_MILLICORES = '500';
            SQL_POD_CONNECTION_LIMIT = '8' }, 8).Processes | Should -Be 1
        [IisWorkerConfiguration]::new(@{ IIS_WORKER_PROCESSES = 'auto'; IIS_CPU_LIMIT_MILLICORES = '8000';
            SQL_POD_CONNECTION_LIMIT = '2' }, 4).Processes | Should -Be 2
    }
    It 'respects the configured minimum memory allocation per worker' {
        [IisWorkerConfiguration]::new(@{ IIS_WORKER_PROCESSES = 'auto'; IIS_CPU_LIMIT_MILLICORES = '4000';
            SQL_POD_CONNECTION_LIMIT = '8'; IIS_MEMORY_LIMIT_BYTES = '536870912' }, 4).Processes | Should -Be 1
        { [IisWorkerConfiguration]::new(@{ IIS_WORKER_PROCESSES = 'auto'; SQL_POD_CONNECTION_LIMIT = '8';
            IIS_MEMORY_LIMIT_BYTES = '134217728' }, 4) } | Should -Throw '*memory budget*'
    }
    It 'preserves single-process standalone configuration and rejects ambiguous multi-process pools' {
        [IisWorkerConfiguration]::new(@{ SQL_MAX_POOL_SIZE = '3' }, 8).ConnectionsPerProcess | Should -Be 3
        { [IisWorkerConfiguration]::new(@{ IIS_WORKER_PROCESSES = '2' }, 8) } | Should -Throw '*SQL_POD_CONNECTION_LIMIT*'
        { [IisWorkerConfiguration]::new(@{ IIS_WORKER_PROCESSES = '4'; IIS_CPU_LIMIT_MILLICORES = '2000';
            SQL_POD_CONNECTION_LIMIT = '8' }, 8) } | Should -Throw
    }
}
