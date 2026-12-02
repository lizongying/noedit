#!/usr/bin/env python3
"""Rebuild Nolang v0.4.49 with the noedit native-link patch."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATCH = ROOT / "scripts/patches/nolang-v0.4.49-native-link.patch"
NOLANG_VERSION = "0.4.49"
SOURCE_URL = (
    "https://github.com/lizongying/nolang/archive/refs/tags/"
    f"v{NOLANG_VERSION}.tar.gz"
)


def checked(command: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> None:
    print("+", subprocess.list2cmdline(command), flush=True)
    subprocess.run(command, cwd=cwd, env=env, check=True)


def nolang_source() -> Path:
    configured = os.environ.get("NOLANG_SRC")
    if configured:
        source = Path(configured).resolve()
        if (source.parent / "Makefile").is_file():
            return source
        raise SystemExit(f"invalid Nolang source root: {source.parent}")

    # The upstream composite action uses Unix tar semantics that do not work
    # reliably with Windows drive-letter paths. Python's tarfile handles those
    # paths natively and keeps the Windows fallback dependency-free.
    (ROOT / "tmp").mkdir(parents=True, exist_ok=True)
    download_dir = Path(tempfile.mkdtemp(prefix="nolang-download-", dir=ROOT / "tmp"))
    archive = download_dir / "source.tar.gz"
    print(f"downloading {SOURCE_URL}", flush=True)
    urllib.request.urlretrieve(SOURCE_URL, archive)
    with tarfile.open(archive, "r:gz") as bundle:
        bundle.extractall(download_dir, filter="data")
    source = download_dir / f"nolang-{NOLANG_VERSION}" / "src"
    if not (source.parent / "Makefile").is_file():
        raise SystemExit("downloaded Nolang source archive has an unexpected layout")
    return source


def main() -> int:
    source = nolang_source()
    upstream_root = source.parent
    # The setup action caches its extracted source. Patch a private copy so
    # repeated jobs and cache hits always start from pristine v0.4.49.
    (ROOT / "tmp").mkdir(parents=True, exist_ok=True)
    source_root = Path(tempfile.mkdtemp(prefix="nolang-v049-", dir=ROOT / "tmp"))
    # Explicitly point git at a non-existent private .git directory. This
    # prevents parent-repository discovery on every host without relying on
    # platform-specific GIT_CEILING_DIRECTORIES path-list syntax.
    patch_env = os.environ.copy()
    patch_env["GIT_DIR"] = str(source_root / ".git")
    patch_env["GIT_WORK_TREE"] = str(source_root)
    shutil.copytree(upstream_root, source_root, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "bin"))
    # Git for Windows may check the patch out with CRLF even though upstream
    # sources use LF. Apply a normalized private copy so core.autocrlf cannot
    # make every context line fail to match.
    patch_copy = source_root.parent / "nolang-ffi-pointer.patch"
    patch_copy.write_text(PATCH.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    checked(["git", "apply", "--check", str(patch_copy)], cwd=source_root, env=patch_env)
    checked(["git", "apply", str(patch_copy)], cwd=source_root, env=patch_env)
    go = shutil.which("go")
    if not go:
        raise SystemExit("Go is required to rebuild Nolang")
    host_env = os.environ.copy()
    host_env["GOOS"] = ""
    host_env["GOARCH"] = ""
    host_env["CGO_ENABLED"] = "0"
    checked([go, "run", "./checker/genstdsig"], cwd=source_root / "src", env=host_env)
    key_result = subprocess.run(
        [go, "run", "./checker/genstdsig", "-key-only"],
        cwd=source_root / "src", env=host_env, capture_output=True, text=True, check=True,
    )
    std_key = key_result.stdout.strip()
    if not std_key:
        raise SystemExit("genstdsig returned an empty standard-library key")
    # The release source archive intentionally omits generated, gitignored
    # artifacts. Generate the embedded std AST before compiling any package
    # that imports checker/stdastembed, including the focused regression tests.
    checked(
        [
            go, "test", "./build", "./mir", "-run",
            "Test(LinkSearchFlags|ZigTargetTriple|FFIPointer)",
            "-ldflags", f"-X github.com/lizongying/nolang/checker.StdSigKey={std_key}",
        ],
        cwd=source_root / "src",
        env=host_env,
    )
    compiler = source_root / "bin" / ("no.exe" if os.name == "nt" else "no")
    compiler.parent.mkdir(parents=True, exist_ok=True)
    ldflags = (
        "-s -w -X main.version=v0.4.49-noedit.1 -X main.buildDate=0 "
        f"-X github.com/lizongying/nolang/checker.StdSigKey={std_key}"
    )
    checked(
        [go, "build", "-ldflags", ldflags, "-o", str(compiler), "./cmd/no"],
        cwd=source_root / "src",
    )
    if not compiler.is_file():
        raise SystemExit(f"patched compiler missing: {compiler}")
    version = subprocess.run([str(compiler), "version"], capture_output=True, text=True, check=True)
    if "v0.4.49-noedit.1" not in version.stdout + version.stderr:
        raise SystemExit(f"unexpected patched compiler version: {version.stdout}{version.stderr}")
    smoke = ROOT / "tmp" / "bootstrap-ffi-smoke.no"
    smoke.write_text(
        "#{c}\nputs = (text *byte) (n i32)\n\n"
        "check = (fd i64, cap i64) (n i32) {\n"
        "    n = 0\n"
        "    capacity = 4096\n"
        "    cap > 0 -> capacity = cap\n"
        "    buf []byte = with-len(capacity)\n"
        "    n = puts(buf as *byte)\n"
        "}\n\nn = 0\nn = check(0, 4)\n...\n",
        encoding="utf-8",
    )
    smoke_env = os.environ.copy()
    smoke_env["NOLANG_AST_CACHE_OFF"] = "1"
    smoke_cc = "/usr/bin/clang" if sys.platform == "darwin" else "zig" if os.name == "nt" else "clang"
    smoke_binary = ROOT / "tmp" / ("bootstrap-ffi-smoke.exe" if os.name == "nt" else "bootstrap-ffi-smoke")
    smoke_cmd = [str(compiler), "build", "-cc", smoke_cc]
    # An explicit target keeps the smoke build on the same code path as the
    # release matrix. On Windows the host-detected triple relies on Zig's
    # cached CRT archives (zigc.lib / compiler_rt.lib), which may be absent
    # after a partially restored CI cache; naming the target forces Zig to
    # materialise the correct runtime for that triple.
    if os.name == "nt":
        smoke_cmd += ["-target", "x86_64-w64-windows-gnu"]
    smoke_cmd += ["-o", str(smoke_binary), str(smoke)]
    checked(smoke_cmd, cwd=ROOT, env=smoke_env)
    smoke_result = subprocess.run(
        [str(smoke_binary)], cwd=ROOT, env=smoke_env,
        capture_output=True, text=True, check=False,
    )
    if smoke_result.returncode != 0 or smoke_result.stdout != "\n":
        raise SystemExit(
            "patched compiler FFI smoke failed:\n"
            + smoke_result.stdout + smoke_result.stderr
        )
    destination = ROOT / "tmp/nolang-v0.4.49/bin" / compiler.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(compiler, destination)
    if os.environ.get("GITHUB_ENV"):
        with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8") as output:
            output.write(f"NO={destination}\n")
    if os.environ.get("GITHUB_PATH"):
        with Path(os.environ["GITHUB_PATH"]).open("a", encoding="utf-8") as output:
            output.write(str(destination.parent) + "\n")
    print(f"patched Nolang compiler: {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
