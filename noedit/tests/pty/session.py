"""Shared terminal-session contract used by TUI tests and benchmarks."""

from __future__ import annotations

import os
import time
from pathlib import Path


class TerminalSession:
    def __init__(self, binary: Path, *args, env=None, rows=24, cols=80):
        self.binary = binary
        self.output = bytearray()
        self.closed = False

    def read_for(self, seconds: float) -> None:
        raise NotImplementedError

    def wait_for(self, needle, timeout: float = 3.0) -> bool:
        if isinstance(needle, str):
            needle = needle.encode()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if needle in self.output:
                return True
            self.read_for(0.05)
        return needle in self.output

    def read_until(self, marker: bytes, timeout: float) -> bytes:
        start = len(self.output)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.read_for(0.05)
            index = self.output.find(marker, start)
            if index >= 0:
                return bytes(self.output[start:index + len(marker)])
        raise TimeoutError(f"terminal output did not contain {marker!r}")

    def drain(self, seconds: float = 0.03) -> None:
        self.read_for(seconds)

    def send(self, data) -> None:
        raise NotImplementedError

    def resize(self, rows: int, cols: int) -> None:
        raise NotImplementedError

    def send_signal(self, signo: int) -> None:
        raise NotImplementedError

    def poll(self):
        raise NotImplementedError

    def wait(self, timeout: float = 3.0) -> int:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.read_for(0.05)
            code = self.poll()
            if code is not None:
                self.read_for(0.05)
                return code
        raise TimeoutError("editor did not exit")

    def kill(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    def assert_restored(self) -> None:
        assert self.poll() is not None
        assert b"\x1b[?1049l" in self.output, "alternate screen was not left"
        assert b"\x1b[?25h" in self.output, "cursor was not restored"

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def create_session(binary: Path, *args, env=None, rows=24, cols=80) -> TerminalSession:
    if os.name == "nt":
        from windows_session import WindowsSession
        return WindowsSession(binary, *args, env=env, rows=rows, cols=cols)
    from posix_session import PosixSession
    return PosixSession(binary, *args, env=env, rows=rows, cols=cols)


def platform_signals() -> tuple[int, ...]:
    if os.name == "nt":
        return (2, 15)
    import signal
    return (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
