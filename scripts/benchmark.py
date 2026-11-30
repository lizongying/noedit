#!/usr/bin/env python3
"""Cross-platform noedit terminal benchmarks using the shared session backend."""

from __future__ import annotations

import argparse
import atexit
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PTY_DIR = ROOT / "noedit/tests/pty"
sys.path.insert(0, str(PTY_DIR))
from build import build_one, compiler_path, host_target, source_version, TARGETS, verify_compiler
from session import create_session


def fixture(directory: Path, name: str, size: int, mode="lines", line_count=None) -> Path:
    path = directory / name
    unit = b"alpha beta gamma delta\r\n" if mode == "crlf" else b"alpha beta gamma delta\n"
    if line_count is not None:
        with path.open("wb") as output:
            full, remaining = divmod(line_count, 10000)
            chunk = unit * 10000
            for _ in range(full):
                output.write(chunk)
            output.write(unit * remaining)
    elif mode == "single":
        path.write_bytes(b"x" * size)
    else:
        data = (unit * (size // len(unit) + 1))[:size]
        if mode == "none" and data.endswith(b"\n"):
            data = data[:-1]
        path.write_bytes(data)
    return path


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)]


def close_session(session):
    try:
        session.send(b"\x11")
        session.wait(timeout=2)
    except (OSError, TimeoutError, AssertionError):
        session.kill()
    finally:
        session.close()


def compact_output(output):
    visible = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", bytes(output))
    return re.sub(rb"\s+", b"", visible)


def wait_save(session, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        visible = compact_output(session.output).replace(b"unsaved", b"")
        if b"saved" in visible or b"replaced" in visible:
            return
        session.read_for(0.05)
    raise TimeoutError(f"save confirmation missing: {compact_output(session.output)!r}")


def peak_rss(sessions):
    if os.name == "nt":
        return max((getattr(session, "peak_rss_bytes", 0) for session in sessions), default=0) / (1024 * 1024)
    import resource
    value = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return value / (1024 * 1024) if sys.platform == "darwin" else value / 1024


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--no", dest="no")
    parser.add_argument("--large", action="store_true")
    options = parser.parse_args(sys.argv[1:] if argv is None else argv)
    version = source_version()
    if options.binary:
        binary = options.binary.resolve()
    else:
        no = compiler_path(options.no)
        verify_compiler(no)
        binary = build_one(TARGETS[host_target()], ROOT / "tmp/noedit", version, no)
    subprocess.run([str(binary), "--version"], stdout=subprocess.DEVNULL, check=True)
    tmp = Path(tempfile.mkdtemp(prefix="noedit-bench-", dir=ROOT / "tmp"))
    atexit.register(shutil.rmtree, tmp, ignore_errors=True)
    sessions = []

    start_samples = []
    for _ in range(10):
        started = time.perf_counter()
        subprocess.run([str(binary), "--version"], stdout=subprocess.DEVNULL, check=True)
        start_samples.append(time.perf_counter() - started)
    print(f"cli cold start median: {statistics.median(start_samples) * 1000:.2f} ms")

    paths = [("1 MiB", fixture(tmp, "1m.txt", 1024 * 1024)), ("10 MiB", fixture(tmp, "10m.txt", 10 * 1024 * 1024))]
    if options.large:
        paths.extend([
            ("50 MiB", fixture(tmp, "50m.txt", 50 * 1024 * 1024)),
            ("1M lines", fixture(tmp, "million-lines.txt", 0, line_count=1_000_000)),
            ("10 MiB single line", fixture(tmp, "single.txt", 10 * 1024 * 1024, "single")),
            ("CRLF", fixture(tmp, "crlf.txt", 1024 * 1024, "crlf")),
            ("no final newline", fixture(tmp, "none.txt", 1024 * 1024, "none")),
        ])
    for label, path in paths:
        started = time.perf_counter()
        session = create_session(binary, path)
        sessions.append(session)
        try:
            first = session.read_until(b"\x1b[?25h", 15)
        finally:
            close_session(session)
        if not first:
            raise RuntimeError(f"no initial frame for {path}")
        print(f"{label} first frame: {(time.perf_counter() - started) * 1000:.2f} ms")

    session = create_session(binary, paths[0][1])
    sessions.append(session)
    try:
        session.read_until(b"\x1b[?25h", 10)
        session.drain()
        latencies = []
        frame_bytes = []
        for _ in range(60):
            started = time.perf_counter()
            session.send(b"x")
            frame = session.read_until(b"\x1b[?25h", 3)
            latencies.append((time.perf_counter() - started) * 1000)
            frame_bytes.append(len(frame))
            session.drain(0.005)
        print(f"key-to-render p95: {percentile(latencies, 0.95):.2f} ms")
        print(f"key-to-render p99: {percentile(latencies, 0.99):.2f} ms")
        print(f"average frame output: {statistics.mean(frame_bytes):.1f} bytes")
    finally:
        close_session(session)

    save_path = paths[0][1]
    session = create_session(binary, save_path)
    sessions.append(session)
    try:
        session.read_until(b"\x1b[?25h", 10)
        session.drain()
        started = time.perf_counter()
        session.send(b"\x13")
        wait_save(session)
        elapsed = time.perf_counter() - started
        print(f"save throughput: {save_path.stat().st_size / max(elapsed, 0.000001) / (1024 * 1024):.2f} MiB/s")
    finally:
        close_session(session)
    print(f"peak child RSS: {peak_rss(sessions):.1f} MiB")
    if not options.large:
        print("pass --large to include 50 MiB, million-line, single-line, CRLF and no-newline fixtures")
    print("Benchmark passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
