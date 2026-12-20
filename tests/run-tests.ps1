$ErrorActionPreference = 'Stop'
$runner = Join-Path $PSScriptRoot '../tools/test-runner'

if (Get-Command py -CommandType Application -ErrorAction Ignore) {
    py -3 -B -X utf8 $runner @args
} elseif (Get-Command python3 -ErrorAction Ignore) {
    python3 -B -X utf8 $runner @args
} else {
    python -B -X utf8 $runner @args
}

exit $LASTEXITCODE
