#!/usr/bin/env python3
"""Build and verify noedit for the six supported native targets."""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "noedit/main.no"
PATCH_ROOT = ROOT / "scripts/patches"
VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$")


@dataclass(frozen=True)
class Target:
    name: str
    runner: str
    nolang: str
    c_triple: str
    compiler: str
    backend: str

    @property
    def os(self) -> str:
        return self.name.split("/")[0]

    @property
    def arch(self) -> str:
        return self.name.split("/")[1]

    @property
    def suffix(self) -> str:
        return ".exe" if self.os == "windows" else ""


TARGETS = {
    "linux/amd64": Target("linux/amd64", "ubuntu-24.04", "x86_64-linux-gnu", "x86_64-linux-gnu", "zig", "posix"),
    "linux/arm64": Target("linux/arm64", "ubuntu-24.04-arm", "aarch64-linux-gnu", "aarch64-linux-gnu", "zig", "posix"),
    # The versioned Apple triple keeps LLVM's module triple aligned with the C
    # objects. The older *-macos-none spelling is normalized by clang to the
    # build host's SDK version (for example macOS 27), silently raising minos.
    "darwin/amd64": Target("darwin/amd64", "macos-15-intel", "x86_64-apple-macosx11.0.0", "x86_64-apple-macos11.0", "clang", "posix"),
    "darwin/arm64": Target("darwin/arm64", "macos-15", "aarch64-apple-macosx11.0.0", "arm64-apple-macos11.0", "clang", "posix"),
    "windows/amd64": Target("windows/amd64", "windows-2025", "x86_64-w64-windows-gnu", "x86_64-w64-windows-gnu", "zig", "windows"),
    "windows/arm64": Target("windows/arm64", "windows-2025", "aarch64-w64-windows-gnu", "aarch64-w64-windows-gnu", "zig", "windows"),
}


def host_target() -> str:
    os_name = {"Darwin": "darwin", "Linux": "linux", "Windows": "windows"}.get(platform.system())
    machine = platform.machine().lower()
    arch = {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(machine)
    if not os_name or not arch or f"{os_name}/{arch}" not in TARGETS:
        raise SystemExit(f"unsupported host: {platform.system()} {machine}")
    return f"{os_name}/{arch}"


def source_version() -> str:
    match = re.search(r"(?m)^VERSION = '([^']+)'", SOURCE.read_text(encoding="utf-8"))
    if not match or not VERSION_RE.fullmatch(match.group(1)):
        raise SystemExit(f"invalid or missing VERSION in {SOURCE}")
    return match.group(1)


def compiler_path(explicit: str | None) -> str:
    candidates = [
        explicit or os.environ.get("NO"),
        str(ROOT / "tmp/nolang-v0.4.41/bin/no"),
        str(ROOT / "tmp/nolang-v0.4.41/bin/no.exe"),
        shutil.which("no"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return str(Path(candidate).resolve())
    raise SystemExit("Nolang compiler not found; set NO or --no")


def verify_compiler(no: str) -> None:
    result = subprocess.run([no, "version"], capture_output=True, text=True, check=False)
    output = result.stdout + result.stderr
    if result.returncode != 0 or "v0.4.41-noedit.1" not in output:
        raise SystemExit(f"compiler must be the patched Nolang v0.4.41-noedit.1: {no}\n{output}")


def run(command: list[str], *, env: dict[str, str] | None = None, cwd: Path = ROOT) -> None:
    print("+", subprocess.list2cmdline(command), flush=True)
    result = subprocess.run(command, cwd=cwd, env=env, check=False)
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def normalized_c_triple(triple: str) -> str:
    # Zig 0.17 renamed the w64 vendor spelling. The public target remains the
    # v0.4.41 triple; only the C-driver spelling is normalized when necessary.
    if "-w64-windows-" in triple:
        return triple.replace("-w64-windows-", "-windows-", 1)
    return triple


def cc_executable(target: Target, zig: str | None = None) -> str:
    if target.compiler == "zig":
        return zig or "zig"
    # LLVM's standalone clang on macOS does not locate the Apple SDK by
    # default. The system driver is required for native Mach-O linking.
    if target.os == "darwin":
        return "/usr/bin/clang"
    return target.compiler


def nolang_cc(target: Target, zig: str | None = None) -> str:
    # Nolang recognizes the Zig driver by its command name and adds the `cc`
    # subcommand itself. Passing an absolute executable path would make it run
    # `zig -O2 ...` as a top-level Zig command.
    if target.compiler == "zig":
        return "zig"
    return cc_executable(target, zig)


def c_command(target: Target, zig: str | None = None) -> list[str]:
    if target.compiler == "zig":
        if not zig:
            raise SystemExit("Zig is required for Linux and Windows targets")
        return [zig, "cc", "--target=" + normalized_c_triple(target.c_triple)]
    return [cc_executable(target), "--target=" + target.c_triple]


def archive_command(target: Target, archive: Path, objects: list[Path], zig: str | None = None) -> list[str]:
    if target.compiler == "zig":
        if not zig:
            raise SystemExit("Zig is required to create this archive")
        return [zig, "ar", "rcs", archive.name, *(obj.name for obj in objects)]
    return ["ar", "rcs", archive.name, *(obj.name for obj in objects)]


def build_platform(target: Target, build_dir: Path, *, zig: str | None = None) -> Path:
    build_dir.mkdir(parents=True, exist_ok=True)
    platform_dir = ROOT / "noedit/src/platform"
    sources = [platform_dir / "terminal_common.c", platform_dir / f"terminal_{target.backend}.c"]
    compiler = c_command(target, zig)
    objects: list[Path] = []
    for source in sources:
        output = build_dir / (source.stem + ".o")
        run([*compiler, "-O2", "-std=c11", "-Wall", "-Wextra", "-Werror", "-c", str(source), "-o", str(output)])
        objects.append(output)
    archive = build_dir / "libnoedit_platform.a"
    # Relative member names avoid host ar implementations rejecting foreign COFF
    # objects (notably Apple ar). Zig ar handles COFF, ELF and Mach-O archives.
    run(archive_command(target, archive, objects, zig), cwd=build_dir)
    return archive


def binary_magic(path: Path, target: Target) -> bool:
    data = path.read_bytes()
    if target.os == "linux":
        return data.startswith(b"\x7fELF")
    if target.os == "darwin":
        return data[:4] in {b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"}
    if len(data) < 64 or not data.startswith(b"MZ"):
        return False
    offset = struct.unpack_from("<I", data, 0x3C)[0]
    return offset + 4 <= len(data) and data[offset:offset + 4] == b"PE\0\0"


def verify_macos_deployment(path: Path) -> None:
    result = subprocess.run(["otool", "-l", str(path)], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise SystemExit(f"otool failed for {path}: {result.stderr.strip()}")
    match = re.search(r"cmd LC_BUILD_VERSION\n(?:.*\n)*?\s*minos ([0-9.]+)", result.stdout)
    if not match:
        raise SystemExit(f"Mach-O has no LC_BUILD_VERSION minimum: {path}")
    actual = match.group(1)
    if actual != "11.0":
        raise SystemExit(f"macOS deployment target is {actual}, want 11.0: {path}")
    print(f"macOS deployment target: {actual}")


def source_diff() -> bytes:
    result = subprocess.run(["git", "diff", "--binary", "--", "noedit/main.no"], cwd=ROOT, capture_output=True, check=False)
    if result.returncode != 0:
        raise SystemExit(result.stderr.decode(errors="replace"))
    return result.stdout


def build_one(target: Target, output: Path, version: str, no: str, *, run_binary: bool = False, args: list[str] | None = None) -> Path:
    if target.compiler == "zig":
        zig = shutil.which("zig")
        if not zig:
            raise SystemExit("Zig not found in PATH")
    else:
        zig = None
        clang = cc_executable(target)
        if not shutil.which(clang):
            raise SystemExit(f"C compiler not found in PATH: {clang}")
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    build_dir = ROOT / "tmp/build" / target.name.replace("/", "-")
    archive = build_platform(target, build_dir, zig=zig)
    before_source = SOURCE.read_bytes()
    before_diff = source_diff()
    env = os.environ.copy()
    env["NOLANG_LINK_DIRS"] = str(build_dir)
    cc = nolang_cc(target, zig)
    command = [no, "build", "-cc", cc, "-target", target.nolang, f"-ld-VERSION={version}", "-o", str(output), "noedit/main.no"]
    run(command, env=env)
    if SOURCE.read_bytes() != before_source or source_diff() != before_diff:
        raise SystemExit("build rewrote noedit/main.no")
    if not output.is_file() or output.stat().st_size == 0:
        raise SystemExit(f"missing or empty output: {output}")
    if not binary_magic(output, target):
        raise SystemExit(f"wrong binary format for {target.name}: {output}")
    if target.os == "darwin":
        verify_macos_deployment(output)
    native = target.name == host_target()
    if native:
        result = subprocess.run([str(output), "--version"], capture_output=True, text=True, check=False)
        actual = result.stdout.strip()
        if result.returncode != 0 or actual != f"noedit {version}":
            raise SystemExit(f"native version mismatch for {target.name}: {actual!r}, rc={result.returncode}")
        print(f"native smoke: {actual}")
    if run_binary:
        if not native:
            raise SystemExit("--run requires the host target")
        result = subprocess.run([str(output), *(args or [])], check=False)
        if result.returncode != 0:
            raise SystemExit(result.returncode)
    return output


def default_output(target: Target, version: str, output_dir: Path | None) -> Path:
    name = f"noedit-{target.os}-{target.arch}-v{version}{target.suffix}"
    return (output_dir or (ROOT / "dist")) / name


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default="host", help="host or one of the six supported targets")
    parser.add_argument("--targets", help="comma/space separated targets; requires --output-dir")
    parser.add_argument("--output", type=Path, help="single output binary")
    parser.add_argument("--output-dir", type=Path, help="directory for named release binaries")
    parser.add_argument("--version", help="release version; defaults to VERSION in main.no")
    parser.add_argument("--no", dest="no", help="patched Nolang v0.4.41 compiler")
    parser.add_argument("--run", action="store_true", help="run the host binary after building")
    parser.add_argument("args", nargs=argparse.REMAINDER, help="arguments passed after --run")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    options = parse_args(sys.argv[1:] if argv is None else argv)
    version = options.version or source_version()
    if not VERSION_RE.fullmatch(version):
        raise SystemExit(f"invalid version: {version}")
    if version != source_version():
        raise SystemExit(f"version {version} does not match main.no VERSION {source_version()}")
    names = re.split(r"[,\s]+", options.targets.strip()) if options.targets else [host_target() if options.target == "host" else options.target]
    names = [name for name in names if name]
    unknown = [name for name in names if name not in TARGETS]
    if unknown:
        raise SystemExit(f"unsupported targets: {', '.join(unknown)}")
    if len(names) != 1 and (options.output or not options.output_dir):
        raise SystemExit("multiple targets require --output-dir and forbid --output")
    no = compiler_path(options.no)
    verify_compiler(no)
    for name in names:
        target = TARGETS[name]
        output = options.output.resolve() if options.output else default_output(target, version, options.output_dir)
        build_one(target, output, version, no, run_binary=options.run, args=options.args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
