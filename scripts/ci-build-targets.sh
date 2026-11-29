#!/usr/bin/env bash
set -euo pipefail

W=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$W"

if [ "$#" -lt 3 ]; then
  echo "usage: $0 OUTPUT_DIR TAG TARGET..." >&2
  echo "  TARGET: linux/amd64 linux/arm64 darwin/amd64 darwin/arm64" >&2
  exit 2
fi

OUT=$1
TAG=$2
shift 2

case "$TAG" in
  v[0-9]*) VERSION=${TAG#v} ;;
  *)
    echo "invalid release tag: $TAG" >&2
    exit 2
    ;;
esac

if ! printf '%s' "$VERSION" | grep -Eq '^[0-9][A-Za-z0-9.+_-]*$'; then
  echo "invalid release version: $VERSION" >&2
  exit 2
fi

NO=${NO:-no}
if ! command -v "$NO" >/dev/null 2>&1; then
  echo "nolang compiler not found: $NO" >&2
  exit 127
fi

python3 - noedit/main.no "$VERSION" <<'PY'
import re
import sys
from pathlib import Path

path = Path(sys.argv[1])
version = sys.argv[2]
source = path.read_text(encoding="utf-8")
updated, count = re.subn(
    r"(?m)^VERSION = '[^']*'",
    f"VERSION = '{version}'",
    source,
    count=1,
)
if count != 1:
    raise SystemExit(f"could not inject VERSION in {path}")
path.write_text(updated, encoding="utf-8")
PY

mkdir -p "$OUT"
HOST_OS=$(uname -s)
HOST_ARCH=$(uname -m)

for target in "$@"; do
  case "$target" in
    linux/amd64)
      TRIPLE=x86_64-linux-gnu
      C_TARGET=x86_64-linux-gnu
      CC=zig
      ;;
    linux/arm64)
      TRIPLE=aarch64-linux-gnu
      C_TARGET=aarch64-linux-gnu
      CC=zig
      ;;
    darwin/amd64)
      TRIPLE=x86_64-macos-none
      C_TARGET=x86_64-apple-macos11.0
      CC=clang
      ;;
    darwin/arm64)
      TRIPLE=aarch64-macos-none
      C_TARGET=arm64-apple-macos11.0
      CC=clang
      ;;
    *)
      echo "unsupported target: $target" >&2
      exit 2
      ;;
  esac

  OS=${target%/*}
  ARCH=${target#*/}
  BUILD_DIR="$W/tmp/build/ci-$OS-$ARCH"
  ARTIFACT="$OUT/noedit-$OS-$ARCH-$TAG"
  mkdir -p "$BUILD_DIR"

  echo "== building $target =="
  CC=$CC NOEDIT_TARGET=$C_TARGET scripts/cc.sh \
    -O2 -std=c11 -Wall -Wextra -Werror \
    -c noedit/src/platform/terminal_posix.c \
    -o "$BUILD_DIR/terminal_posix.o"

  if [ "$CC" = zig ]; then
    zig ar rcs "$BUILD_DIR/libnoedit_platform.a" "$BUILD_DIR/terminal_posix.o"
  else
    ar rcs "$BUILD_DIR/libnoedit_platform.a" "$BUILD_DIR/terminal_posix.o"
  fi

  CC=$CC \
  NOEDIT_TARGET=$C_TARGET \
  NOEDIT_LIB_SUBDIR=ci-$OS-$ARCH \
    "$NO" build \
    -cc scripts/cc.sh \
    -target "$TRIPLE" \
    -o "$ARTIFACT" \
    noedit/main.no

  chmod +x "$ARTIFACT"
  case "$target" in
    linux/*) file "$ARTIFACT" | grep -q 'ELF' ;;
    darwin/*) file "$ARTIFACT" | grep -q 'Mach-O' ;;
  esac

  NATIVE_OS=''
  case "$HOST_OS" in
    Linux) NATIVE_OS=linux ;;
    Darwin) NATIVE_OS=darwin ;;
  esac
  NATIVE_ARCH=''
  case "$HOST_ARCH" in
    x86_64|amd64) NATIVE_ARCH=amd64 ;;
    arm64|aarch64) NATIVE_ARCH=arm64 ;;
  esac
  if [ "$OS" = "$NATIVE_OS" ] && [ "$ARCH" = "$NATIVE_ARCH" ]; then
    ACTUAL=$("$ARTIFACT" --version)
    if [ "$ACTUAL" != "noedit $VERSION" ]; then
      echo "unexpected version from $ARTIFACT: $ACTUAL" >&2
      exit 1
    fi
    echo "smoke: $ACTUAL"
  fi
done
