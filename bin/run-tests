#!/bin/sh
set -eu

CDPATH= cd -- "$(dirname -- "$0")/.."
export TEST_RUNNER_LAUNCHER="$0"
export PYTHONPYCACHEPREFIX="$PWD/.cache/python"

exec python3 -X utf8 tools/test-runner "$@"
