#!/bin/sh
set -eu
W=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$W"
exec python3 scripts/benchmark.py "$@"
