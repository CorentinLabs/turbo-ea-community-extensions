#!/usr/bin/env python3
"""Copy core's teax.py into tools/teax.py, byte for byte, and record where it came from.

    python tools/sync_teax.py --core /path/to/turbo-ea            # a local checkout
    python tools/sync_teax.py --commit <40-hex sha>               # download from GitHub

A local checkout must have the file committed (``--allow-uncommitted`` records it as
``uncommitted``, which the online drift check then rejects until it is synced from a commit).
Afterwards run ``pytest`` to re-check every validator against the new copy.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess  # nosec B404
import sys
import urllib.request
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
TARGET = TOOLS / "teax.py"
REF = TOOLS / "core-ref.txt"
CORE_REPO = "vincentmakes/turbo-ea"
CORE_PATH = "scripts/extension-tools/teax.py"


def write_ref(commit: str, data: bytes) -> None:
    REF.write_text(
        "# Where tools/teax.py was copied from. Written by tools/sync_teax.py; do not edit.\n"
        f"repository={CORE_REPO}\n"
        f"path={CORE_PATH}\n"
        f"commit={commit}\n"
        f"sha256={hashlib.sha256(data).hexdigest()}\n",
        encoding="utf-8",
    )


def from_checkout(core: Path, allow_uncommitted: bool) -> tuple[str, bytes]:
    data = (core / CORE_PATH).read_bytes()
    git = ["git", "-C", str(core)]
    commit = subprocess.run(  # nosec B603
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    dirty = subprocess.run(  # nosec B603
        [*git, "status", "--porcelain", "--", CORE_PATH], check=True, capture_output=True, text=True
    ).stdout.strip()
    if dirty:
        if not allow_uncommitted:
            sys.exit(
                f"{CORE_PATH} has uncommitted changes in {core}; "
                "commit them or pass --allow-uncommitted"
            )
        commit = f"uncommitted (working tree on {commit})"
    return commit, data


def from_github(commit: str) -> tuple[str, bytes]:
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        sys.exit("--commit must be a full 40-character commit sha")
    url = f"https://raw.githubusercontent.com/{CORE_REPO}/{commit}/{CORE_PATH}"
    with urllib.request.urlopen(url, timeout=30) as resp:  # nosec B310
        return commit, resp.read()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--core", type=Path, help="path to a turbo-ea checkout")
    group.add_argument("--commit", help="core commit to download the file from")
    parser.add_argument("--allow-uncommitted", action="store_true")
    args = parser.parse_args()
    commit, data = (
        from_checkout(args.core, args.allow_uncommitted) if args.core else from_github(args.commit)
    )
    TARGET.write_bytes(data)
    write_ref(commit, data)
    has_rules = b"def community_problems(" in data
    print(f"tools/teax.py <- {CORE_REPO}@{commit} ({len(data)} bytes)")
    print(f"community_problems present: {'yes' if has_rules else 'NO'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
