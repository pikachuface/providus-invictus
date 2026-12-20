$ErrorActionPreference = 'Stop'
$runner = Join-Path $PSScriptRoot '../tools/test-runner'

# Legacy PowerShell drops empty arguments, which would run all tests.
if ($args -contains '' -or $args -contains $null) {
    [Console]::Error.WriteLine('Expected a directory under tests/.')
    exit 2
}

$python = Get-Command -Name py, python, python3 `
    -CommandType Application -ErrorAction Ignore |
    Select-Object -First 1

if (-not $python) {
    [Console]::Error.WriteLine('Install Python 3.9 or later.')
    exit 127
}

$options = @('-B', '-X', 'utf8')
if ($python.Name -in 'py', 'py.exe') {
    $options = @('-3') + $options
}

& $python.Source @options $runner @args
exit $LASTEXITCODE
