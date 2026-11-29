#!/usr/bin/env bash
set -eu
W=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
CC=${CC:-clang}
TARGETFLAGS=''
SDKFLAGS=''
if [ -n "${NOEDIT_TARGET:-}" ]; then
  TARGETFLAGS="-target $NOEDIT_TARGET"
  SDKFLAGS=''
elif [ -n "${SDKROOT:-}" ]; then
  SDKFLAGS="-isysroot $SDKROOT"
elif command -v xcrun >/dev/null 2>&1; then
  SDK=$(xcrun --sdk macosx --show-sdk-path 2>/dev/null || true)
  if [ -n "$SDK" ]; then
    SDKFLAGS="-isysroot $SDK"
  fi
fi
LIBDIR="$W/tmp/build${NOEDIT_LIB_SUBDIR:+/$NOEDIT_LIB_SUBDIR}"
LINKFLAGS="-L$LIBDIR"
case " $* " in
  *" -c "*) LINKFLAGS='' ;;
esac
if [ "$CC" = "zig" ]; then
  args=()
  while [ "$#" -gt 0 ]; do
    if [ "$#" -ge 2 ] && [ "$1" = "-x" ] && [ "$2" = "ir" ]; then
      shift 2
      continue
    fi
    args+=("$1")
    shift
  done
  exec zig cc $TARGETFLAGS $SDKFLAGS \
    $LINKFLAGS \
    "${args[@]}"
fi
exec "$CC" $TARGETFLAGS $SDKFLAGS \
  $LINKFLAGS \
  "$@"
