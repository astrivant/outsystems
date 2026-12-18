BeforeAll {
    $root = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
    Add-Type -Path @((Join-Path $root 'services/iis/App_Code/AdaptiveConcurrency.cs'),
        (Join-Path $root 'services/iis/App_Code/IisResourceSampler.cs'))
    function Get-AdmissionTestOption {
        param([bool]$Enabled = $true, [int]$Initial = 2, [int]$Maximum = 8, [int]$QueueLimit = 4)
        return [AdmissionOptions]::new($Enabled, 1, $Initial, $Maximum, 1, $QueueLimit, 1, 100, 1, 0.2, 0.05, 0.05, 0.9, 0.9)
    }
}

Describe 'Bounded PID application concurrency' {
    It 'rejects invalid counts, nonfinite gains and invalid resource measurements' {
        { [AdmissionOptions]::new($true, 1, 9, 8, 1, 4, 1, 100, 1, 0.2, 0.05, 0.05, 0.9, 0.9) } | Should -Throw
        { [AdmissionOptions]::new($true, 1, 2, 8, 1, 4, 1, 100, [double]::NaN, 0.2, 0.05, 0.05, 0.9, 0.9) } | Should -Throw
        { [AdmissionPressure]::new(-1, 0) } | Should -Throw
    }
    It 'holds idle and unsaturated samples instead of winding up at low traffic' {
        $controller = [AdmissionController]::new((Get-AdmissionTestOption))
        1..100 | ForEach-Object { $null = $controller.Update(1, 10, 0, 10, $false, [AdmissionPressure]::new(0.1, 0.1)) }
        $controller.Limit | Should -Be 2
        $controller.Update(1, 0, 0, 0, $true, [AdmissionPressure]::new(0.1, 0.1)) | Should -Be 2
    }
    It 'increases under demand while keeping the SQL share and per-window step bounded' {
        $controller = [AdmissionController]::new((Get-AdmissionTestOption))
        $previous = 2
        1..100 | ForEach-Object {
            $limit = $controller.Update(1, 100, 0, 20, $true, [AdmissionPressure]::new(0.2, 0.2))
            $limit | Should -BeGreaterOrEqual 1
            $limit | Should -BeLessOrEqual 8
            [Math]::Abs($limit - $previous) | Should -BeLessOrEqual 1
            $previous = $limit
        }
        $controller.Limit | Should -Be 8
        $controller.Update(1, 100, 0, 500, $true, [AdmissionPressure]::new(0.2, 0.2)) | Should -BeLessThan 8
    }
    It 'backs off for CPU, memory and dependency failures independently' {
        foreach ($pressure in @([AdmissionPressure]::new(0.95, 0.1), [AdmissionPressure]::new(0.1, 0.95))) {
            $controller = [AdmissionController]::new((Get-AdmissionTestOption -Initial 4))
            $controller.Update(1, 100, 0, 20, $true, $pressure) | Should -Be 3
            $controller.Reason | Should -Be 'pressure'
        }
        $controller = [AdmissionController]::new((Get-AdmissionTestOption -Initial 4))
        $controller.Update(1, 100, 1, 20, $true, [AdmissionPressure]::new(0.1, 0.1)) | Should -Be 3
    }
    It 'rolls back an increase that loses throughput while raising latency' {
        $controller = [AdmissionController]::new((Get-AdmissionTestOption))
        $controller.Update(1, 100, 0, 10, $true, [AdmissionPressure]::new(0.1, 0.1)) | Should -Be 3
        $controller.Update(1, 80, 0, 20, $true, [AdmissionPressure]::new(0.1, 0.1)) | Should -Be 2
        $controller.Reason | Should -Be 'throughput-rollback'
    }
    It 'tracks a generated throughput knee as capacity falls and rises' {
        $controller = [AdmissionController]::new((Get-AdmissionTestOption))
        foreach ($knee in @(4, 2, 5)) {
            $rates = @()
            for ($epoch = 0; $epoch -lt 60; $epoch++) {
                $slots = $controller.Limit
                $excess = [Math]::Max(0, $slots - $knee)
                $rate = [Math]::Min($slots, $knee) * 120.0 / (1 + 0.15 * $excess * $excess)
                $latency = $slots * 1000.0 / $rate
                $cpu = $slots / (2.0 * $knee)
                $null = $controller.Update(1, [int]$rate, 0, $latency, $true, [AdmissionPressure]::new($cpu, 0.2))
                if ($epoch -ge 20) { $rates += $rate }
            }
            ($rates | Measure-Object -Average).Average | Should -BeGreaterThan ($knee * 120 * 0.85)
        }
    }
    It 'restores the preceding target after a floor-clipped multi-slot reduction' {
        $options = [AdmissionOptions]::new($true, 1, 4, 8, 4, 4, 1, 100, 1, 0.2, 0.05, 0.05, 0.9, 0.9)
        $controller = [AdmissionController]::new($options)
        $controller.Update(1, 100, 0, 20, $true, [AdmissionPressure]::new(1, 0.1)) | Should -Be 1
        $controller.Update(1, 50, 0, 10, $true, [AdmissionPressure]::new(0.1, 0.1)) | Should -Be 4
    }
    It 'keeps static concurrency fixed under pressure' {
        $controller = [AdmissionController]::new((Get-AdmissionTestOption -Enabled $false -Initial 4))
        $controller.Update(1, 100, 10, 500, $true, [AdmissionPressure]::new(1, 1)) | Should -Be 4
    }
}

Describe 'Owned asynchronous request leases' {
    It 'queues and transfers exactly one lease while repeated disposal is harmless' {
        $gate = [AdaptiveAdmission]::new((Get-AdmissionTestOption -Initial 1 -Maximum 1), { return 0.0 }, { return [AdmissionPressure]::new(0, 0) })
        $first = $gate.EnterAsync(30000, [Threading.CancellationToken]::None).GetAwaiter().GetResult()
        $waiting = $gate.EnterAsync(30000, [Threading.CancellationToken]::None)
        $waiting.IsCompleted | Should -BeFalse
        $first.Dispose()
        $second = $waiting.GetAwaiter().GetResult()
        $first.Dispose()
        $gate.Snapshot().active | Should -Be 1
        $second.Dispose()
        $gate.Snapshot().active | Should -Be 0
    }
    It 'cancels a queued waiter deterministically and preserves the active owner' {
        $gate = [AdaptiveAdmission]::new((Get-AdmissionTestOption -Initial 1 -Maximum 1), { return 0.0 }, { return [AdmissionPressure]::new(0, 0) })
        $first = $gate.EnterAsync(30000, [Threading.CancellationToken]::None).GetAwaiter().GetResult()
        $cancel = [Threading.CancellationTokenSource]::new()
        try {
            $waiting = $gate.EnterAsync(30000, $cancel.Token)
            $cancel.Cancel()
            $waiting.GetAwaiter().GetResult() | Should -BeNullOrEmpty
            $gate.Snapshot().active | Should -Be 1
            $gate.Snapshot().waiting | Should -Be 0
        }
        finally { $cancel.Dispose(); $first.Dispose() }
    }
    It 'bounds queued claims and closes admission while existing work drains' {
        $gate = [AdaptiveAdmission]::new((Get-AdmissionTestOption -Initial 1 -Maximum 1 -QueueLimit 1), { return 0.0 }, { return [AdmissionPressure]::new(0, 0) })
        $first = $gate.EnterAsync(30000, [Threading.CancellationToken]::None).GetAwaiter().GetResult()
        $waiting = $gate.EnterAsync(30000, [Threading.CancellationToken]::None)
        $gate.EnterAsync(30000, [Threading.CancellationToken]::None).GetAwaiter().GetResult() | Should -BeNullOrEmpty
        $gate.Close()
        $waiting.GetAwaiter().GetResult() | Should -BeNullOrEmpty
        $gate.EnterAsync(30000, [Threading.CancellationToken]::None).GetAwaiter().GetResult() | Should -BeNullOrEmpty
        $gate.Snapshot().active | Should -Be 1
        $first.Dispose()
        $gate.Snapshot().active | Should -Be 0
        $gate.Snapshot().closed | Should -BeTrue
    }
}
