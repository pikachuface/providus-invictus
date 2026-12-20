$ErrorActionPreference = 'Stop'
$runner = Join-Path $PSScriptRoot '../tools/test-runner'

# Legacy PowerShell drops empty arguments, which would run all tests.
if ($args -contains '' -or $args -contains $null) {
    [Console]::Error.WriteLine('Expected a directory under tests/.')
    exit 2
}

$candidates = Get-Command -Name py, python, python3 -All `
    -CommandType Application -ErrorAction Ignore
$checkVersion = 'import sys; print(sys.version_info >= (3, 9))'

foreach ($python in $candidates) {
    $options = @('-B', '-X', 'utf8')
    if ($python.Name -in 'py', 'py.exe') {
        $options = @('-3') + $options
    }

    try {
        $supported = & $python.Source @options -c $checkVersion 2>$null
    } catch {
        continue
    }
    if ($LASTEXITCODE -ne 0 -or $supported -ne 'True') {
        continue
    }

    & $python.Source @options $runner @args
    exit $LASTEXITCODE
}

[Console]::Error.WriteLine('Install Python 3.9 or later.')
exit 127
