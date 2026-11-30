"""POSIX PTY backend for the shared terminal-session contract."""

from __future__ import annotations

import errno
import fcntl
import os
import pty
import select
import signal
import struct
import subprocess
import termios
from pathlib import Path

from session import TerminalSession


class PosixSession(TerminalSession):
    def __init__(self, binary: Path, *args, env=None, rows=24, cols=80):
        super().__init__(binary, *args, env=env, rows=rows, cols=cols)
        self.master, self.slave = pty.openpty()
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        self.original_termios = termios.tcgetattr(self.slave)
        child_env = os.environ.copy()
        child_env["TERM"] = "xterm-256color"
        if env:
            child_env.update(env)

        def preexec():
            os.setsid()
            fcntl.ioctl(self.slave, termios.TIOCSCTTY, 0)

        try:
            self.proc = subprocess.Popen(
                [str(binary), *map(str, args)],
                stdin=self.slave,
                stdout=self.slave,
                stderr=self.slave,
                env=child_env,
                preexec_fn=preexec,
                close_fds=True,
            )
        except BaseException:
            os.close(self.master)
            os.close(self.slave)
            raise
        os.set_blocking(self.master, False)

    def read_for(self, seconds: float) -> None:
        import time
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            ready, _, _ = select.select([self.master], [], [], max(0, deadline - time.monotonic()))
            if not ready:
                return
            try:
                data = os.read(self.master, 65536)
            except OSError as exc:
                if exc.errno in (errno.EIO, errno.EBADF):
                    return
                raise
            if not data:
                return
            self.output.extend(data)

    def send(self, data) -> None:
        if isinstance(data, str):
            data = data.encode()
        view = memoryview(data)
        while view:
            written = os.write(self.master, view)
            view = view[written:]

    def resize(self, rows: int, cols: int) -> None:
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        os.kill(self.proc.pid, signal.SIGWINCH)

    def send_signal(self, signo: int) -> None:
        os.kill(self.proc.pid, signo)

    def poll(self):
        return self.proc.poll()

    def kill(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self.kill()
        finally:
            os.close(self.master)
            os.close(self.slave)

    def assert_restored(self) -> None:
        super().assert_restored()
        try:
            current = termios.tcgetattr(self.slave)
        except termios.error:
            current = termios.tcgetattr(self.master)
        assert current == self.original_termios, "termios was not restored"
