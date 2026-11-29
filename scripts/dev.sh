#!/bin/sh
set -eu
W=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$W"
mkdir -p tmp/build
NO=${NO:-$W/tmp/nolang-v0.4.40/bin/no}
if [ ! -x "$NO" ]; then
  NO=no
fi
scripts/cc.sh -std=c11 -Wall -Wextra -Werror \
  -c noedit/src/platform/terminal_posix.c \
  -o tmp/build/terminal_posix.o
ar rcs tmp/build/libnoedit_platform.a tmp/build/terminal_posix.o
"$NO" build -cc scripts/cc.sh -o tmp/noedit noedit/main.no
exec tmp/noedit "$@"
