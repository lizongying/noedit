#!/bin/sh
set -eu
W=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$W"
if [ ! -x tmp/noedit ]; then
  sh scripts/dev.sh --help >/dev/null
fi
python3 - "$@" <<'PY'
import atexit
import errno
import fcntl
import math
import os
import pty
import resource
import select
import shutil
import signal
import statistics
import struct
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

binary = Path("tmp/noedit").resolve()
large = "--large" in sys.argv[1:]
tmp = Path(tempfile.mkdtemp(prefix="noedit-bench-", dir="tmp"))
atexit.register(shutil.rmtree, tmp, ignore_errors=True)


def fixture(name, size, mode="lines", line_count=None):
    path = tmp / name
    if line_count is not None:
        unit = b"alpha beta gamma delta\n"
        with path.open("wb") as output:
            full, remaining = divmod(line_count, 10000)
            chunk = unit * 10000
            for _ in range(full):
                output.write(chunk)
            output.write(unit * remaining)
    elif mode == "single":
        path.write_bytes(b"x" * size)
    elif mode == "crlf":
        unit = b"alpha beta gamma delta\r\n"
        path.write_bytes((unit * (size // len(unit) + 1))[:size])
    elif mode == "none":
        unit = b"alpha beta gamma delta\n"
        data = (unit * (size // len(unit) + 1))[:size]
        path.write_bytes(data[:-1] if data.endswith(b"\n") else data)
    else:
        unit = b"alpha beta gamma delta\n"
        path.write_bytes((unit * (size // len(unit) + 1))[:size])
    return path


class Session:
    def __init__(self, path):
        self.master, self.slave = pty.openpty()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        self.proc = subprocess.Popen(
            [str(binary), str(path)],
            stdin=self.slave,
            stdout=self.slave,
            stderr=self.slave,
            env={**os.environ, "TERM": "xterm-256color"},
            start_new_session=True,
        )
        os.set_blocking(self.master, False)

    def read_until(self, marker, timeout):
        data = bytearray()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ready, _, _ = select.select([self.master], [], [], max(0, deadline - time.monotonic()))
            if not ready:
                break
            try:
                chunk = os.read(self.master, 65536)
            except OSError as exc:
                if exc.errno in (errno.EIO, errno.EBADF):
                    break
                raise
            if not chunk:
                break
            data.extend(chunk)
            if marker in data:
                break
        return bytes(data)

    def drain(self, seconds=0.03):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            ready, _, _ = select.select([self.master], [], [], max(0, deadline - time.monotonic()))
            if not ready:
                return
            try:
                if not os.read(self.master, 65536):
                    return
            except OSError:
                return

    def send(self, data):
        os.write(self.master, data)

    def close(self):
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        os.close(self.master)
        os.close(self.slave)


def cold_start(path):
    started = time.perf_counter()
    session = Session(path)
    first = session.read_until(b"\x1b[?25h", 10)
    elapsed = time.perf_counter() - started
    session.close()
    if not first:
        raise RuntimeError(f"no initial frame for {path}")
    return elapsed


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)]


start_samples = []
for _ in range(10):
    started = time.perf_counter()
    subprocess.run([str(binary), "--version"], stdout=subprocess.DEVNULL, check=True)
    start_samples.append(time.perf_counter() - started)
print(f"cli cold start median: {statistics.median(start_samples) * 1000:.2f} ms")

paths = [("1 MiB", fixture("1m.txt", 1024 * 1024))]
paths.append(("10 MiB", fixture("10m.txt", 10 * 1024 * 1024)))
if large:
    paths.extend([
        ("50 MiB", fixture("50m.txt", 50 * 1024 * 1024)),
        ("1M lines", fixture("million-lines.txt", 0, line_count=1_000_000)),
        ("10 MiB single line", fixture("single.txt", 10 * 1024 * 1024, "single")),
        ("CRLF", fixture("crlf.txt", 1024 * 1024, "crlf")),
        ("no final newline", fixture("none.txt", 1024 * 1024, "none")),
    ])
for label, path in paths:
    print(f"{label} first frame: {cold_start(path) * 1000:.2f} ms")

session = Session(paths[0][1])
session.read_until(b"\x1b[?25h", 5)
session.drain()
latencies = []
frame_bytes = []
for _ in range(60):
    started = time.perf_counter()
    session.send(b"x")
    frame = session.read_until(b"\x1b[?25h", 2)
    latencies.append((time.perf_counter() - started) * 1000)
    frame_bytes.append(len(frame))
    session.drain(0.005)
print(f"key-to-render p95: {percentile(latencies, 0.95):.2f} ms")
print(f"key-to-render p99: {percentile(latencies, 0.99):.2f} ms")
print(f"average frame output: {statistics.mean(frame_bytes):.1f} bytes")
session.close()

save_path = paths[0][1]
session = Session(save_path)
session.read_until(b"\x1b[?25h", 5)
session.drain()
started = time.perf_counter()
session.send(b"\x13")
saved = bytearray()
deadline = time.monotonic() + 5
while time.monotonic() < deadline and b"saved" not in saved:
    saved.extend(session.read_until(b"saved", 0.2))
elapsed = time.perf_counter() - started
session.send(b"\x11")
session.close()
print(f"save throughput: {save_path.stat().st_size / max(elapsed, 0.000001) / (1024 * 1024):.2f} MiB/s")
rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
if sys.platform == "darwin":
    rss /= 1024 * 1024
else:
    rss /= 1024
print(f"peak child RSS: {rss:.1f} MiB")
if not large:
    print("pass --large to include 50 MiB, million-line, single-line, CRLF and no-newline fixtures")
PY
