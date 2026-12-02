#!/usr/bin/env python3
"""Fail closed before a release tag is allowed to build or publish."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_TARGETS = {"linux/amd64", "linux/arm64", "darwin/amd64", "darwin/arm64", "windows/amd64", "windows/arm64"}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def main() -> int:
    tag = git("tag", "--points-at", "HEAD")
    if not re.fullmatch(r"v\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", tag):
        raise SystemExit(f"expected exactly one semantic-version tag at HEAD, got {tag!r}")
    version = tag[1:]
    source = (ROOT / "noedit/main.no").read_text(encoding="utf-8")
    match = re.search(r"(?m)^VERSION = '([^']+)'", source)
    if not match or match.group(1) != version:
        raise SystemExit(f"tag {tag} does not match noedit/main.no VERSION")
    package = (ROOT / "noedit/package.noml").read_text(encoding="utf-8")
    if not re.search(r"version:\s*'v0\.4\.49'", package):
        raise SystemExit("package.noml must use compiler v0.4.49")
    if git("cat-file", "-t", tag) != "tag":
        raise SystemExit(f"{tag} is not an annotated tag")
    if tag == "v0.1.0":
        raise SystemExit("v0.1.0 is immutable and must never be rebuilt")
    targets = re.findall(r'"([a-z]+/[a-z0-9]+)": Target\(', (ROOT / "scripts/build.py").read_text(encoding="utf-8"))
    if set(targets) != EXPECTED_TARGETS:
        raise SystemExit(f"unexpected build target matrix: {targets}")
    repository = os.environ.get("GITHUB_REPOSITORY")
    token = os.environ.get("GITHUB_TOKEN")
    if not repository or not token:
        raise SystemExit("GITHUB_REPOSITORY and GITHUB_TOKEN are required for release preflight")
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repository}/releases/tags/{tag}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            release = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
    else:
        raise SystemExit(f"release already exists; refusing to update: {release['html_url']}")
    print(f"release preflight passed: {tag}, annotated, six targets, AST package, no existing Release")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
