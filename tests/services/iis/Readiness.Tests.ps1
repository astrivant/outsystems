BeforeAll {
    Import-Module (Join-Path $PSScriptRoot '../../e2e/iis/Fixture.psm1') -Force
}

Describe 'Bounded SQL readiness diagnostics' {
    BeforeEach {
        Mock Start-Sleep {} -ModuleName Fixture
        Mock Write-Stage {} -ModuleName Fixture
    }
    It 'returns immediately for a ready application' {
        Mock Invoke-WebRequest { return [pscustomobject]@{ StatusCode = 200 } } -ModuleName Fixture
        Wait-FixtureEndpoint -Url 'http://127.0.0.1/readyz'
        Should -Invoke Invoke-WebRequest -ModuleName Fixture -Times 1 -Exactly
        Should -Invoke Start-Sleep -ModuleName Fixture -Times 0 -Exactly
        Should -Invoke Write-Stage -ModuleName Fixture -Times 0 -Exactly
    }
    It 'reports HTTP refusal and allowlisted SQL numbers without exposing extra status fields' {
        Mock Invoke-WebRequest {
            return [pscustomobject]@{ StatusCode = 503 }
        } -ModuleName Fixture
        Mock Invoke-WebRequest {
            return [pscustomobject]@{ Content = '{"runtimeConfigured":true,"sqlConfigured":true,"lastSqlErrorNumber":18456,"lastSqlErrorClass":14,"lastSqlErrorState":1,"password":"synthetic-hidden"}' }
        } -ModuleName Fixture -ParameterFilter { ([uri]$Uri).AbsolutePath -eq '/status' }
        { Wait-FixtureEndpoint -Url 'http://127.0.0.1/readyz' } | Should -Throw '*transport=Success status=503*'
        Should -Invoke Invoke-WebRequest -ModuleName Fixture -Times 11 -Exactly
        Should -Invoke Write-Stage -ModuleName Fixture -Times 1 -Exactly -ParameterFilter {
            $Message -eq 'IIS readiness diagnostic: runtime=True sql_configured=True sql_number=18456 sql_class=14 sql_state=1'
        }
    }
    It 'preserves the transport timeout when the optional status probe also fails' {
        Mock Invoke-WebRequest {
            throw [Net.WebException]::new('Synthetic timeout', $null, [Net.WebExceptionStatus]::Timeout, $null)
        } -ModuleName Fixture
        { Wait-FixtureEndpoint -Url 'http://127.0.0.1/readyz' } | Should -Throw '*transport=Timeout status=0*'
        Should -Invoke Start-Sleep -ModuleName Fixture -Times 9 -Exactly
        Should -Invoke Write-Stage -ModuleName Fixture -Times 1 -Exactly -ParameterFilter {
            $Message -eq 'IIS readiness diagnostic: status_probe=unavailable'
        }
    }
    It 'preserves readiness refusal when optional status JSON is malformed' {
        Mock Invoke-WebRequest { return [pscustomobject]@{ StatusCode = 503; Content = '{invalid' } } -ModuleName Fixture
        { Wait-FixtureEndpoint -Url 'http://127.0.0.1/readyz' } | Should -Throw '*status=503*'
        Should -Invoke Write-Stage -ModuleName Fixture -Times 1 -Exactly -ParameterFilter {
            $Message -eq 'IIS readiness diagnostic: status_probe=unavailable'
        }
    }
}
