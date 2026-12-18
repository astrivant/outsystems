Describe 'Bounded IIS cold-start probes' {
    BeforeAll {
        $script:probe = Join-Path $PSScriptRoot 'Invoke-Probe.ps1'
    }
    BeforeEach {
        Mock Start-Sleep {}
        Mock Invoke-WebRequest {
            param($Uri)
            $content = switch ($Uri.AbsolutePath) {
                '/startupz' { 'configured' }
                '/' { '<title>Relay Supply | Device Store</title><script src="/assets/test.js"></script>' }
                '/healthz' { 'live' }
                default { 'asset' }
            }
            return [pscustomobject]@{ StatusCode = 200; Content = $content }
        }
    }
    It 'waits for applied runtime configuration before checking the storefront' {
        Mock Invoke-WebRequest {
            Should -Invoke Invoke-WebRequest -Times 1 -Exactly -ParameterFilter { $Uri.AbsolutePath -eq '/startupz' }
            return [pscustomobject]@{ StatusCode = 200;
                Content = '<title>Relay Supply | Device Store</title><script src="/assets/test.js"></script>' }
        } -ParameterFilter { $Uri.AbsolutePath -eq '/' }
        & $script:probe
        Should -Invoke Invoke-WebRequest -Times 5 -Exactly
        Should -Invoke Start-Sleep -Times 0 -Exactly
    }
    It 'recovers a transient static-asset timeout without repeating successful endpoints' {
        $script:assetAttempts = 0
        Mock Invoke-WebRequest {
            $script:assetAttempts++
            if ($script:assetAttempts -eq 1) {
                throw [Net.WebException]::new('Synthetic timeout', $null, [Net.WebExceptionStatus]::Timeout, $null)
            }
            return [pscustomobject]@{ StatusCode = 200; Content = 'asset' }
        } -ParameterFilter { $Uri.AbsolutePath -eq '/assets/test.js' }
        & $script:probe
        Should -Invoke Invoke-WebRequest -Times 2 -Exactly -ParameterFilter { $Uri.AbsolutePath -eq '/assets/test.js' }
        Should -Invoke Invoke-WebRequest -Times 1 -Exactly -ParameterFilter { $Uri.AbsolutePath -eq '/startupz' }
        Should -Invoke Start-Sleep -Times 1 -Exactly -ParameterFilter { $Milliseconds -eq 1000 }
    }
    It 'fails persistent startup after its hard attempt ceiling with capped exponential waits' {
        Mock Invoke-WebRequest {
            throw [Net.WebException]::new('Synthetic timeout', $null, [Net.WebExceptionStatus]::Timeout, $null)
        }
        { & $script:probe } | Should -Throw '*Synthetic timeout*'
        Should -Invoke Invoke-WebRequest -Times 30 -Exactly
        Should -Invoke Start-Sleep -Times 1 -Exactly -ParameterFilter { $Milliseconds -eq 1000 }
        Should -Invoke Start-Sleep -Times 1 -Exactly -ParameterFilter { $Milliseconds -eq 2000 }
        Should -Invoke Start-Sleep -Times 27 -Exactly -ParameterFilter { $Milliseconds -eq 4000 }
    }
    It 'admits a cold worker after more transient failures than the previous startup ceiling' {
        $script:startupAttempts = 0
        Mock Invoke-WebRequest {
            $script:startupAttempts++
            if ($script:startupAttempts -le 7) {
                throw [Net.WebException]::new('Synthetic cold worker', $null, [Net.WebExceptionStatus]::ConnectFailure, $null)
            }
            return [pscustomobject]@{ StatusCode = 200; Content = 'configured' }
        } -ParameterFilter { $Uri.AbsolutePath -eq '/startupz' }
        & $script:probe
        Should -Invoke Invoke-WebRequest -Times 8 -Exactly -ParameterFilter { $Uri.AbsolutePath -eq '/startupz' }
        Should -Invoke Start-Sleep -Times 7 -Exactly
    }
    It 'fails permanent transport errors immediately' {
        Mock Invoke-WebRequest {
            throw [Net.WebException]::new('Synthetic trust failure', $null, [Net.WebExceptionStatus]::TrustFailure, $null)
        }
        { & $script:probe } | Should -Throw '*Synthetic trust failure*'
        Should -Invoke Invoke-WebRequest -Times 1 -Exactly
        Should -Invoke Start-Sleep -Times 0 -Exactly
    }
    It 'rejects a successful response with missing runtime configuration' {
        Mock Invoke-WebRequest { return [pscustomobject]@{ StatusCode = 200; Content = 'unexpected' } }
        { & $script:probe } | Should -Throw '*applied runtime configuration*'
        Should -Invoke Invoke-WebRequest -Times 1 -Exactly
        Should -Invoke Start-Sleep -Times 0 -Exactly
    }
}
