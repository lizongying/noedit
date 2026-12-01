#!/usr/bin/env python3
"""Validate release assets and write the canonical SHA-256 manifest."""

from __future__ import annotations

import argparse
import hashlib
import struct
import zipfile
from pathlib import Path

TARGETS = ("linux/amd64", "linux/arm64", "darwin/amd64", "darwin/arm64", "windows/amd64", "windows/arm64")
AST_ASSET = "noedit-ast.zip"
MANIFEST = "checksums-sha256.txt"


def asset_name(target: str, version: str) -> str:
    os_name, arch = target.split("/")
    return f"noedit-{os_name}-{arch}-v{version}" + (".exe" if os_name == "windows" else "")


def valid_magic(path: Path, target: str) -> bool:
    data = path.read_bytes()
    os_name = target.split("/")[0]
    if os_name == "linux":
        return data.startswith(b"\x7fELF")
    if os_name == "darwin":
        return data[:4] in {b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"}
    if len(data) < 64 or not data.startswith(b"MZ"):
        return False
    offset = struct.unpack_from("<I", data, 0x3C)[0]
    return offset + 4 <= len(data) and data[offset:offset + 4] == b"PE\0\0"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("version")
    options = parser.parse_args()
    directory = options.directory.resolve()
    binary_names = {asset_name(target, options.version) for target in TARGETS}
    expected = binary_names | {AST_ASSET}
    entries = list(directory.iterdir())
    names = {entry.name for entry in entries}
    actual = names - {MANIFEST}
    if actual != expected:
        raise SystemExit(f"release asset mismatch:\nexpected: {sorted(expected)}\nactual: {sorted(actual)}")
    for entry in entries:
        if entry.is_symlink() or not entry.is_file() or (entry.name != MANIFEST and entry.stat().st_size == 0):
            raise SystemExit(f"unsafe or empty release asset: {entry.name}")
    for target in TARGETS:
        path = directory / asset_name(target, options.version)
        if not valid_magic(path, target):
            raise SystemExit(f"wrong binary format for {target}: {path.name}")
    ast_path = directory / AST_ASSET
    with zipfile.ZipFile(ast_path) as bundle:
        if not bundle.namelist() or bundle.testzip() is not None:
            raise SystemExit(f"invalid AST package: {ast_path.name}")
    lines = []
    ast_bytes = ast_path.read_bytes()
    lines.append(f"{hashlib.sha256(ast_bytes).hexdigest()}  {AST_ASSET}\n")
    for target in TARGETS:
        path = directory / asset_name(target, options.version)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.name}\n")
    manifest = directory / MANIFEST
    manifest.write_text("".join(lines), encoding="utf-8")
    if manifest.read_text(encoding="utf-8") != "".join(lines):
        raise SystemExit("checksum manifest read-back mismatch")
    final = {entry.name for entry in directory.iterdir()}
    if final != expected | {manifest.name}:
        raise SystemExit("manifest contains unexpected entries")
    for line in lines:
        digest, name = line.rstrip("\n").split("  ", 1)
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f"checksum verification failed: {name}")
    print(f"verified {len(binary_names)} binaries, {AST_ASSET}, and {MANIFEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
