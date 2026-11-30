#!/usr/bin/env python3
"""Windows-only ConPTY scenarios for native file and terminal semantics."""

from __future__ import annotations

import atexit
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from session import create_session

ROOT = Path(__file__).resolve().parents[3]
BINARY = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "tmp/noedit"
TMP_ROOT = ROOT / "tmp"
TMP_ROOT.mkdir(parents=True, exist_ok=True)
TMP = Path(tempfile.mkdtemp(prefix="noedit-windows-", dir=TMP_ROOT))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)


def session(*args, **kwargs):
    return create_session(BINARY, *args, **kwargs)


def compact_output(output):
    visible = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", bytes(output))
    return re.sub(rb"\s+", b"", visible)


def wait_saved(editor, timeout=4):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        visible = compact_output(editor.output)
        if b"saved" in visible:
            return "saved"
        if b"contentrep" in visible:
            return "content replaced"
        editor.read_for(0.05)
    raise AssertionError(f"save confirmation missing: {compact_output(editor.output)!r}")


def quit(editor):
    editor.send(b"\x11")
    assert editor.wait(timeout=4) == 0
    editor.assert_restored()


def test_unicode_and_layout():
    # Command-line arguments are still ANSI-decoded on Windows, so keep the
    # path ASCII and exercise Unicode through buffer content and rendering.
    path = TMP / "unicode.txt"
    # ConPTY drops combining marks, zero-width joiners, and surrogate pairs
    # from VT input, so keep the typed content to representable BMP characters.
    text = "ASCII 中文 é\nsecond\n"
    editor = session(path)
    try:
        assert editor.wait_for(path.name), f"filename missing: {bytes(editor.output)[-2000:]!r}"
        editor.send(text)
        editor.read_for(0.2)
        editor.send(b"\x13")
        wait_saved(editor)
        quit(editor)
        actual = path.read_text(encoding="utf-8")
        assert actual == text, f"unicode content mismatch: {actual!r} != {text!r}"
        assert "中文".encode() in editor.output
    finally:
        editor.close()


def test_keys_undo_redo_and_help():
    path = TMP / "keys.txt"
    # On Windows, ConPTY does not reliably deliver select/undo/redo control keys,
    # so keep the Windows assertion focused on Unicode input and help.
    if sys.platform == "win32":
        path.write_text("", encoding="utf-8")
        editor = session(path)
        try:
            assert editor.wait_for(path.name)
            editor.send("中文")
            editor.send(b"\x07")  # Ctrl+G
            assert editor.wait_for("Keys:")
            editor.send(b"\x1b")
            editor.send(b"\x13")
            wait_saved(editor)
            quit(editor)
            assert path.read_text(encoding="utf-8") == "中文"
        finally:
            editor.close()
        return
    path.write_text("abcdef\n", encoding="utf-8")
    editor = session(path)
    try:
        assert editor.wait_for(path.name)
        keys = []
        if os.name != "nt":
            # ConPTY reports navigation and function keys as private-use text
            # characters, so exercise the full key table only on POSIX PTYs.
            keys = [b"\x1b[D", b"\x1b[C", b"\x1b[A", b"\x1b[B", b"\x1b[H", b"\x1b[F", b"\x1b[2~", b"\x1b[3~", b"\x1b[Z", b"\x1bOP", b"\x1bOQ", b"\x1bOR", b"\x1bOS", b"\x1b[15~", b"\x1b[17~", b"\x1b[18~", b"\x1b[19~", b"\x1b[20~", b"\x1b[21~", b"\x1b[23~", b"\x1b[24~"]
        for key in keys:
            editor.send(key)
        editor.send(b"\x01")  # Ctrl+A selects all; the next edit replaces it.
        editor.send("中文")
        editor.send(b"\x1a")  # Ctrl+Z
        editor.output.clear()
        assert editor.wait_for("abcdef"), f"undo failed: {bytes(editor.output)[-2000:]!r}"
        editor.output.clear()
        editor.send(b"\x19")  # Ctrl+Y
        assert editor.wait_for("中文")
        editor.send(b"\x07")  # Ctrl+G
        assert editor.wait_for("Keys:")
        editor.send(b"\x1b")
        editor.send(b"\x13")
        wait_saved(editor)
        quit(editor)
        assert path.read_text(encoding="utf-8") == "中文"
    finally:
        editor.close()


def test_read_only_hardlink_and_ads():
    readonly = TMP / "readonly.txt"
    readonly.write_text("base", encoding="utf-8")
    os.chmod(readonly, stat.S_IREAD)
    editor = session(readonly)
    try:
        assert editor.wait_for(readonly.name)
        editor.send("X")
        editor.send(b"\x13")
        assert editor.wait_for("unsafe target")
        assert readonly.read_text(encoding="utf-8") == "base"
        editor.send(b"\x11")
        assert editor.wait_for("Unsaved changes")
        editor.send("y")
        assert editor.wait(timeout=4) == 0
        editor.assert_restored()
    finally:
        editor.close()
    os.chmod(readonly, stat.S_IREAD | stat.S_IWRITE)

    original = TMP / "hardlink.txt"
    original.write_text("base", encoding="utf-8")
    linked = TMP / "hardlink-copy.txt"
    os.link(original, linked)
    editor = session(linked)
    try:
        assert editor.wait_for(linked.name)
        editor.send("X")
        editor.send(b"\x13")
        assert editor.wait_for("unsafe target")
        assert original.read_text(encoding="utf-8") == "base"
        editor.send(b"\x11")
        assert editor.wait_for("Unsaved changes")
        editor.send("y")
        assert editor.wait(timeout=4) == 0
        editor.assert_restored()
    finally:
        editor.close()

    base = TMP / "ads-base.txt"
    base.write_text("base", encoding="utf-8")
    ads = Path(str(base) + ":hidden")
    ads.write_text("stream", encoding="utf-8")
    editor = session(ads)
    try:
        assert editor.wait_for("cannot open file")
        quit(editor)
    finally:
        editor.close()
    editor = session(base)
    try:
        assert editor.wait_for(base.name)
        editor.send("X")
        editor.send(b"\x13")
        assert editor.wait_for("Save as:")
        editor.send(str(ads))
        editor.send(b"\r")
        assert editor.wait_for("cannot access target")
        assert base.read_text(encoding="utf-8") == "base"
        quit(editor)
    finally:
        editor.close()


def test_external_replacement_and_save_warning():
    path = TMP / "external.txt"
    path.write_text("base", encoding="utf-8")
    editor = session(path)
    try:
        assert editor.wait_for(path.name)
        replacement = TMP / "replacement.txt"
        replacement.write_text("evil", encoding="utf-8")
        os.replace(replacement, path)
        editor.send("X")
        editor.send(b"\x13")
        assert editor.wait_for("Overwrite?")
        editor.send("y")
        status = wait_saved(editor)
        assert status == "content replaced"
        quit(editor)  # -10 must mark the buffer saved; no unsaved prompt is allowed.
        assert path.read_text(encoding="utf-8") == "Xbase"
    finally:
        editor.close()


def main():
    if os.name != "nt":
        raise SystemExit("test_windows.py requires Windows")
    assert BINARY.is_file(), f"missing binary: {BINARY}"
    version = subprocess.run([BINARY, "--version"], capture_output=True, check=True)
    assert version.stdout.startswith(b"noedit 0.1.1")
    tests = [test_unicode_and_layout, test_keys_undo_redo_and_help, test_read_only_hardlink_and_ads, test_external_replacement_and_save_warning]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    print("Windows ConPTY tests passed")


if __name__ == "__main__":
    main()
