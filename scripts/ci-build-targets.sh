#!/usr/bin/env bash
set -euo pipefail
W=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$W"
if [ "$#" -lt 3 ]; then
  echo "usage: $0 OUTPUT_DIR TAG TARGET..." >&2
  exit 2
fi
OUT=$1
TAG=$2
shift 2
case "$TAG" in
  v*) VERSION=${TAG#v} ;;
  *) echo "invalid release tag: $TAG" >&2; exit 2 ;;
esac
exec python3 scripts/build.py --version "$VERSION" --output-dir "$OUT" --targets "$*"
