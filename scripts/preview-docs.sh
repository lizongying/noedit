#!/bin/sh
set -eu
W=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PORT=${PORT:-8000}

printf '文档预览: http://localhost:%s\n' "$PORT"
exec python3 -m http.server "$PORT" --bind 127.0.0.1 --directory "$W/docs"
