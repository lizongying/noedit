#!/usr/bin/env python3
"""End-to-end tests for noedit using only the Python standard library."""

import atexit
import errno
import fcntl
import os
import pty
import select
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BINARY = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "tmp/noedit"
TMP = Path(tempfile.mkdtemp(prefix="noedit-pty-"))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)


class PtyEditor:
    def __init__(self, *args, env=None, rows=12, cols=60):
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

        self.proc = subprocess.Popen(
            [str(BINARY), *map(str, args)],
            stdin=self.slave,
            stdout=self.slave,
            stderr=self.slave,
            env=child_env,
            preexec_fn=preexec,
            close_fds=True,
        )
        os.set_blocking(self.master, False)
        self.output = bytearray()

    def read_for(self, seconds):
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

    def wait_for(self, needle, timeout=3.0):
        if isinstance(needle, str):
            needle = needle.encode()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if needle in self.output:
                return True
            self.read_for(0.05)
        return needle in self.output

    def send(self, data):
        if isinstance(data, str):
            data = data.encode()
        os.write(self.master, data)

    def resize(self, rows, cols):
        fcntl.ioctl(self.slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        os.kill(self.proc.pid, signal.SIGWINCH)

    def wait(self, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.read_for(0.05)
            code = self.proc.poll()
            if code is not None:
                self.read_for(0.05)
                return code
        raise AssertionError("editor did not exit")

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        os.close(self.master)
        os.close(self.slave)


def assert_restored(editor):
    assert editor.proc.poll() is not None
    try:
        current_termios = termios.tcgetattr(editor.slave)
    except termios.error:
        current_termios = termios.tcgetattr(editor.master)
    assert current_termios == editor.original_termios, "termios was not restored"
    assert b"\x1b[?1049l" in editor.output, "alternate screen was not left"
    assert b"\x1b[?25h" in editor.output, "cursor was not restored"


def test_cli():
    help_run = subprocess.run([BINARY, "--help"], capture_output=True, check=False)
    assert help_run.returncode == 0
    assert b"Usage: noedit" in help_run.stdout
    assert b"\x1b" not in help_run.stdout
    version_run = subprocess.run([BINARY, "--version"], capture_output=True, check=False)
    assert version_run.returncode == 0
    assert version_run.stdout.startswith(b"noedit ")
    non_tty = subprocess.run([BINARY], input=b"", capture_output=True, check=False)
    assert non_tty.returncode == 2
    assert b"requires a TTY" in non_tty.stderr + non_tty.stdout
    assert b"\x1b" not in non_tty.stderr + non_tty.stdout


def test_edit_mouse_save():
    path = TMP / "mouse file.txt"
    path.write_text("base", encoding="utf-8")
    editor = PtyEditor("--mouse=on", path)
    try:
        assert editor.wait_for("mouse file.txt")
        editor.send(b"\x1b[<0;4;1M\x1b[<0;4;1m")
        editor.read_for(0.15)
        editor.send("X")
        editor.read_for(0.2)
        editor.send(b"\x13")
        assert editor.wait_for("saved")
        editor.send(b"\x11")
        assert editor.wait(timeout=3) == 0
        actual = path.read_text(encoding="utf-8")
        assert actual == "baXse", f"unexpected mouse edit result: {actual!r}"
        assert_restored(editor)
    finally:
        editor.close()


def test_paste_resize_focus():
    path = TMP / "paste.txt"
    editor = PtyEditor(path)
    try:
        assert editor.wait_for("paste.txt")
        editor.send(b"\x1b[I")
        editor.send(b"\x1b[200~hello\nworld\x1b[201~")
        assert editor.wait_for("2:6")
        editor.resize(8, 30)
        assert editor.wait_for(b"\x1b[H", timeout=2)
        editor.send(b"\x13")
        assert editor.wait_for("saved")
        editor.send(b"\x11")
        assert editor.wait(timeout=3) == 0
        assert path.read_bytes() == b"hello\nworld"
        assert_restored(editor)
    finally:
        editor.close()


def test_tabs():
    first = TMP / "first.txt"
    second = TMP / "second.txt"
    first.write_text("one", encoding="utf-8")
    second.write_text("two", encoding="utf-8")
    editor = PtyEditor(first, second)
    try:
        assert editor.wait_for("second.txt")
        editor.send(b"\x1b[1;5I")
        assert editor.wait_for("first.txt")
        editor.send("!")
        editor.send(b"\x13")
        assert editor.wait_for("saved")
        editor.send(b"\x11\x11")
        assert editor.wait(timeout=3) == 0
        first_text = first.read_text(encoding="utf-8")
        second_text = second.read_text(encoding="utf-8")
        assert first_text == "!one", f"unexpected first tab: {first_text!r}"
        assert second_text == "two", f"unexpected second tab: {second_text!r}"
        assert_restored(editor)
    finally:
        editor.close()


def test_signals():
    for signo in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        path = TMP / f"signal-{signo}.txt"
        editor = PtyEditor(path)
        try:
            assert editor.wait_for(path.name)
            os.kill(editor.proc.pid, signo)
            assert editor.wait(timeout=3) == 0
            assert_restored(editor)
        finally:
            editor.close()


def test_mouse_off_and_dumb():
    path = TMP / "keyboard.txt"
    editor = PtyEditor("--mouse=off", path)
    try:
        assert editor.wait_for(path.name)
        assert b"\x1b[?1002h" not in editor.output
        editor.send("ok")
        editor.send(b"\x13")
        assert editor.wait_for("saved")
        editor.send(b"\x11")
        assert editor.wait(timeout=3) == 0
        assert path.read_text(encoding="utf-8") == "ok"
        assert_restored(editor)
    finally:
        editor.close()

    dumb = PtyEditor(path, env={"TERM": "dumb"})
    try:
        assert dumb.wait(timeout=3) == 2
        assert b"TERM=dumb" in dumb.output
        assert b"\x1b[?1049h" not in dumb.output
    finally:
        dumb.close()


def test_control_sequence_sanitization():
    path = TMP / "controls.txt"
    path.write_bytes(b"safe\x1b]52;c;evil\x07end")
    editor = PtyEditor(path)
    try:
        assert editor.wait_for("controls.txt")
        assert b"\x1b]52;c;evil" not in editor.output
        assert b"<ESC>]52;c;evil" in editor.output
        os.kill(editor.proc.pid, signal.SIGTERM)
        assert editor.wait(timeout=3) == 0
        assert_restored(editor)
    finally:
        editor.close()


def test_save_conflict():
    path = TMP / "conflict.txt"
    path.write_text("base", encoding="utf-8")
    original = path.stat()
    editor = PtyEditor(path)
    try:
        assert editor.wait_for(path.name)
        editor.send("X")
        editor.read_for(0.1)
        path.write_text("evil", encoding="utf-8")
        os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
        editor.send(b"\x13")
        assert editor.wait_for("Overwrite?")
        editor.send("n")
        editor.read_for(0.1)
        assert path.read_text(encoding="utf-8") == "evil"
        editor.output.clear()
        editor.send(b"\x13")
        assert editor.wait_for("Overwrite?")
        editor.send("y")
        assert editor.wait_for("saved")
        editor.send(b"\x11")
        assert editor.wait(timeout=3) == 0
        assert path.read_text(encoding="utf-8") == "Xbase"
        assert_restored(editor)
    finally:
        editor.close()


def test_save_as_conflict():
    target = TMP / "save-as-target.txt"
    target.write_text("old", encoding="utf-8")
    editor = PtyEditor()
    try:
        assert editor.wait_for("Untitled")
        editor.send("new")
        editor.send(b"\x13")
        assert editor.wait_for("Save as:")
        editor.send(str(target))
        editor.send(b"\r")
        assert editor.wait_for("Overwrite?")
        editor.send("n")
        editor.read_for(0.1)
        assert target.read_text(encoding="utf-8") == "old"
        editor.output.clear()
        editor.send(b"\x13")
        assert editor.wait_for("Save as:")
        editor.send(str(target))
        editor.send(b"\r")
        assert editor.wait_for("Overwrite?")
        editor.send("y")
        assert editor.wait_for("saved")
        editor.send(b"\x11")
        assert editor.wait(timeout=3) == 0
        assert target.read_text(encoding="utf-8") == "new"
        assert_restored(editor)
    finally:
        editor.close()


def test_large_file_confirmation():
    path = TMP / "large.txt"
    chunk = b"x" * (1024 * 1024)
    with path.open("wb") as output:
        for _ in range(64):
            output.write(chunk)
        output.write(b"x")
    editor = PtyEditor(path, rows=12, cols=60)
    try:
        assert editor.wait_for("Load anyway?", timeout=5)
        editor.send("y")
        assert editor.wait_for(path.name, timeout=15)
        editor.send(b"\x11")
        assert editor.wait(timeout=5) == 0
        assert_restored(editor)
    finally:
        editor.close()


def main():
    assert BINARY.is_file(), f"missing binary: {BINARY}"
    tests = [
        test_cli,
        test_edit_mouse_save,
        test_paste_resize_focus,
        test_tabs,
        test_signals,
        test_mouse_off_and_dumb,
        test_control_sequence_sanitization,
        test_save_conflict,
        test_save_as_conflict,
        test_large_file_confirmation,
    ]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print("PTY tests passed")


if __name__ == "__main__":
    main()
