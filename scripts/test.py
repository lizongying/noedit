#!/usr/bin/env python3
"""Build and run every noedit test on the current native platform."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from build import ROOT, TARGETS, binary_magic, build_one, build_platform, compiler_path, host_target, nolang_cc, source_version, verify_compiler


def run_checked(command: list[str], *, env: dict[str, str] | None = None, timeout: int = 180) -> subprocess.CompletedProcess:
    print("+", subprocess.list2cmdline(command), flush=True)
    try:
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        print((exc.stdout or b"").decode(errors="replace") if isinstance(exc.stdout, bytes) else exc.stdout or "", file=sys.stderr)
        raise SystemExit(f"test timed out after {timeout}s: {command[0]}") from exc
    if result.stdout:
        print(result.stdout, end="" if result.stdout.endswith("\n") else "\n")
    if result.stderr:
        print(result.stderr, end="" if result.stderr.endswith("\n") else "\n", file=sys.stderr)
    if result.returncode != 0:
        raise SystemExit(f"test failed with exit code {result.returncode}: {subprocess.list2cmdline(command)}")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, help="already-built native binary; otherwise build the host")
    parser.add_argument("--no", dest="no", help="patched Nolang v0.4.41 compiler")
    parser.add_argument("--version", help="expected application version")
    options = parser.parse_args(sys.argv[1:] if argv is None else argv)
    version = options.version or source_version()
    no = compiler_path(options.no)
    verify_compiler(no)
    target = TARGETS[host_target()]
    binary = options.binary.resolve() if options.binary else build_one(target, ROOT / "tmp/noedit", version, no)
    if not binary.is_file() or not binary_magic(binary, target):
        raise SystemExit(f"not a valid {target.name} binary: {binary}")
    result = subprocess.run([str(binary), "--version"], capture_output=True, text=True, check=False)
    if result.returncode != 0 or result.stdout.strip() != f"noedit {version}":
        raise SystemExit(f"wrong native binary version: {result.stdout.strip()!r}")

    zig = shutil.which("zig") if target.compiler == "zig" else None
    build_dir = ROOT / "tmp/build" / target.name.replace("/", "-")
    build_platform(target, build_dir, zig=zig)
    env = os.environ.copy()
    env["NOLANG_LINK_DIRS"] = str(build_dir)
    tests_dir = ROOT / "tmp/tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    sources = sorted(path for path in (ROOT / "noedit/tests").glob("*.no") if path.name != "test.no")
    passed = 0
    failed = 0
    for source in sources:
        output = tests_dir / (source.stem + target.suffix)
        command = [no, "build", "-cc", nolang_cc(target, zig), "-target", target.nolang, "-o", str(output), str(source.relative_to(ROOT))]
        print(f"== {source.stem} ==", flush=True)
        try:
            run_checked(command, env=env, timeout=120)
            result = run_checked([str(output)], timeout=90)
            if not re.search(r"tests? passed|PASS|passed:\s*[1-9]", result.stdout, re.IGNORECASE):
                raise SystemExit(f"test produced no explicit pass marker: {source.name}")
            passed += 1
            print(f"PASS {source.stem}")
        except SystemExit:
            failed += 1
            print(f"FAIL {source.stem}", file=sys.stderr)
            if failed:
                # Keep building the remaining suites so one run reports all failures.
                continue
    pty_dir = ROOT / "noedit/tests/pty"
    if os.name == "nt":
        _r = _sp_min = None
        import subprocess as _sp2
        _r = _sp2.run([sys.executable, str(pty_dir / "conpty_min.py")], capture_output=True, text=True, timeout=60)
        print("MIN CTYPES stdout:", _r.stdout, "\nMIN CTYPES stderr:", _r.stderr)
    if os.name == "nt" and zig:
        probe_src = pty_dir / "conpty_probe.c"
        probe_exe = tests_dir / ("conpty_probe" + target.suffix)
        run_checked([zig, "cc", "--target=x86_64-windows-gnu", "-std=c11",
                     "-D_WIN32_WINNT=0x0A00", str(probe_src), "-o", str(probe_exe)], timeout=120)
        import subprocess as _sp
        _env = os.environ.copy()
        _env["PROBE_BINARY"] = str(binary)
        _env["NOEDIT_DIAG"] = "1"
        _r = _sp.run([str(probe_exe)], env=_env, capture_output=True, text=True, timeout=60)
        print("PROBE stdout:", _r.stdout)
        print("PROBE stderr:", _r.stderr)
    try:
        run_checked([sys.executable, str(pty_dir / "test_tui.py"), str(binary)], timeout=240)
        if os.name == "nt":
            run_checked([sys.executable, str(pty_dir / "test_windows.py"), str(binary)], timeout=240)
        passed += 1
        print("PASS terminal integration")
    except SystemExit:
        failed += 1
        print("FAIL terminal integration", file=sys.stderr)
    print(f"--- Test Summary ---\npassed: {passed}\nfailed: {failed}\ntotal: {passed + failed}")
    if failed:
        print("SOME TESTS FAILED")
        return 1
    print("ALL TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
