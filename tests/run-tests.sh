#!/bin/sh
set -eu

runner="$(dirname "$0")/../tools/test-runner"
exec python3 -B -X utf8 "$runner" "$@"
