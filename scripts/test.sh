#!/bin/sh
set -eu
W=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$W"
mkdir -p tmp/build tmp/tests
NO=${NO:-$W/tmp/nolang-v0.4.40/bin/no}
if [ ! -x "$NO" ]; then
  NO=no
fi

scripts/cc.sh -std=c11 -Wall -Wextra -Werror \
  -c noedit/src/platform/terminal_posix.c \
  -o tmp/build/terminal_posix.o
ar rcs tmp/build/libnoedit_platform.a tmp/build/terminal_posix.o

"$NO" build -cc scripts/cc.sh -o tmp/noedit noedit/main.no

for source in noedit/tests/*.no; do
  name=$(basename "$source" .no)
  [ "$name" = test ] && continue
  echo "== $name =="
  "$NO" build -cc scripts/cc.sh -o "tmp/tests/$name" "$source"
  "tmp/tests/$name"
done

python3 noedit/tests/pty/test_tui.py tmp/noedit
