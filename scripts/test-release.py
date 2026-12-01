#!/usr/bin/env python3
"""Focused positive and negative tests for release verification."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("verify_release", ROOT / "scripts/verify-release.py")
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def fixture(directory: Path) -> None:
    for target in module.TARGETS:
        path = directory / module.asset_name(target, "0.1.1")
        if target.startswith("linux/"):
            path.write_bytes(b"\x7fELFfixture")
        elif target.startswith("darwin/"):
            path.write_bytes(b"\xcf\xfa\xed\xfefixture")
        else:
            pe = bytearray(128)
            pe[:2] = b"MZ"
            pe[0x3C:0x40] = (64).to_bytes(4, "little")
            pe[64:68] = b"PE\0\0"
            path.write_bytes(pe)
    with zipfile.ZipFile(directory / module.AST_ASSET, "w") as bundle:
        bundle.writestr("main.gob", b"fixture")


def expect_failure(directory: Path) -> None:
    original = sys.argv
    try:
        sys.argv = ["verify-release.py", str(directory), "0.1.1"]
        module.main()
    except SystemExit:
        return
    finally:
        sys.argv = original
    raise AssertionError("invalid release assets were accepted")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="release-verifier-", dir=ROOT / "tmp"))
    valid = tmp / "valid"
    valid.mkdir()
    fixture(valid)
    original = sys.argv
    try:
        sys.argv = ["verify-release.py", str(valid), "0.1.1"]
        assert module.main() == 0
        assert len((valid / "checksums-sha256.txt").read_text().splitlines()) == len(module.TARGETS) + 1
        missing = tmp / "missing"
        missing.mkdir()
        fixture(missing)
        (missing / module.asset_name("windows/arm64", "0.1.1")).unlink()
        expect_failure(missing)
        missing_ast = tmp / "missing-ast"
        missing_ast.mkdir()
        fixture(missing_ast)
        (missing_ast / module.AST_ASSET).unlink()
        expect_failure(missing_ast)
        corrupt = tmp / "corrupt"
        corrupt.mkdir()
        fixture(corrupt)
        (corrupt / module.asset_name("linux/amd64", "0.1.1")).write_bytes(b"not ELF")
        expect_failure(corrupt)
        extra = tmp / "extra"
        extra.mkdir()
        fixture(extra)
        (extra / "unexpected.txt").write_text("extra")
        expect_failure(extra)
    finally:
        sys.argv = original
    print("release verifier tests passed: valid, missing, missing AST, corrupt, extra")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
