#!/bin/sh
set -eu

runner="$(dirname "$0")/../tools/test-runner"
export TEST_RUNNER_LAUNCHER="$0"
exec python3 -B -X utf8 "$runner" "$@"
