# Compile the same request-owned timing core used by the deployed IIS handler.
BeforeAll {
    Add-Type -Path (Join-Path $PSScriptRoot '../../../services/iis/App_Code/ServiceTiming.cs')
}
Describe 'Measured request and SQL boundaries' {
    It 'preserves awaited values and exports only finite role timing aliases' {
        $timing = [ServiceTiming]::new()
        $call = [Func[System.Threading.Tasks.Task[int]]] { [System.Threading.Tasks.Task]::FromResult(42) }
        $timing.Sql[int]($call).GetAwaiter().GetResult() | Should -Be 42
        $header = $timing.Header('read', 'sql-write')
        $header | Should -Match '^iis-read;dur=[0-9]+\.[0-9]{3},sql-write;dur=[0-9]+\.[0-9]{3}$'
        $header | Should -Not -Match 'Server=|Password=|https:'
    }
    It 'keeps unobserved SQL duration absent' {
        $timing = [ServiceTiming]::new()
        $timing.Header('read', 'sql-write') | Should -Match '^iis-read;dur=[0-9]+\.[0-9]{3}$'
    }
    It 'rejects arbitrary endpoint-like aliases' {
        $timing = [ServiceTiming]::new()
        { $timing.Header('read', 'https://example.invalid') } | Should -Throw
    }
}
