<#
.SYNOPSIS
Check or wrap the owned executable PowerShell scripts with named main functions.
.PARAMETER Write
Apply the parser-validated wrapper to flat scripts; the default reports required changes.
.DESCRIPTION
Uses PowerShell's AST for parameter boundaries and rejects multiline string literals
or mixed existing function/body layouts. Module files and Pester definitions retain
their native declaration structure. INFO diagnostics use stderr.
#>
[CmdletBinding()]
param([switch]$Write)

function Invoke-EntrypointMain {
    <# .SYNOPSIS Validate the finite owned script inventory and optionally apply safe main wrappers. #>
    [CmdletBinding()]
    param([switch]$Write)

    $ErrorActionPreference = 'Stop'
    $root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
    $directories = @('scripts/ci', 'services/iis', 'tests/e2e/iis', 'tests/services/iis')
    [Console]::Error.WriteLine('[INFO] PowerShell entrypoint scan started: write=' + $Write)
    foreach ($directory in $directories) {
        foreach ($file in Get-ChildItem -LiteralPath (Join-Path $root $directory) -Filter '*.ps1' -File) {
            if ($file.Name.EndsWith('.Tests.ps1')) { continue }
            $tokens = $null
            $errors = $null
            $ast = [Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$errors)
            if ($errors.Count -gt 0 -or $null -eq $ast.ParamBlock) { throw 'An owned entrypoint has invalid syntax or lacks explicit parameters.' }
            $statements = @($ast.EndBlock.Statements)
            $functions = @($statements | Where-Object { $_ -is [Management.Automation.Language.FunctionDefinitionAst] })
            if ($functions.Count -gt 0) {
                if ($functions.Count -ne ($statements.Count - 1) -or $statements[-1].Extent.Text -notmatch 'Invoke-\w+Main') {
                    throw ('Mixed top-level logic requires review: ' + $directory + '/' + $file.Name)
                }
                continue
            }
            if (-not $Write) { throw ('A named main wrapper is required: ' + $directory + '/' + $file.Name) }
            $multiline = $ast.FindAll({ param($node)
                ($node -is [Management.Automation.Language.StringConstantExpressionAst] -or
                 $node -is [Management.Automation.Language.ExpandableStringExpressionAst]) -and
                $node.Extent.StartLineNumber -ne $node.Extent.EndLineNumber
            }, $true)
            if ($multiline.Count -gt 0) { throw 'Multiline string contents require a separately reviewed transformation.' }
            $content = Get-Content -Raw -LiteralPath $file.FullName
            $prefix = $content.Substring(0, $ast.ParamBlock.Extent.EndOffset).TrimEnd()
            $body = $content.Substring($ast.ParamBlock.Extent.EndOffset).Trim()
            $parameters = $ast.ParamBlock.Extent.Text
            if ($parameters -notmatch '\[CmdletBinding\(') { $parameters = "[CmdletBinding()]`n" + $parameters }
            $name = 'Invoke-' + ($file.BaseName -replace '[^a-zA-Z0-9]', '') + 'Main'
            $indented = (($parameters + "`n`n" + $body) -split "`r?`n" | ForEach-Object { if ($_.Length -eq 0) { '' } else { '    ' + $_ } }) -join "`n"
            $output = $prefix + "`n`nfunction $name {`n" + $indented + "`n}`n`n$name @PSBoundParameters`n"
            [void][Management.Automation.Language.Parser]::ParseInput($output, [ref]$tokens, [ref]$errors)
            if ($errors.Count -gt 0) { throw 'The generated main wrapper failed PowerShell parsing.' }
            [IO.File]::WriteAllText($file.FullName, $output, [Text.UTF8Encoding]::new($false))
            [Console]::Error.WriteLine('[INFO] Wrapped PowerShell entrypoint: ' + $directory + '/' + $file.Name)
        }
    }
    [Console]::Error.WriteLine('[INFO] PowerShell entrypoint scan completed')
}

Invoke-EntrypointMain -Write:$Write
