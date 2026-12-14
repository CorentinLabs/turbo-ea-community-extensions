#!/usr/bin/env python3
"""Check that tools/teax.py is exactly the core file recorded in tools/core-ref.txt.

    python tools/check_teax_drift.py            # local: the copy matches the recorded sha256
    python tools/check_teax_drift.py --online   # also: core has that file at that commit
    python tools/check_teax_drift.py --latest   # also: report if core's main has moved on

``--online`` fails on a mismatch; ``--latest`` only reports (core may move ahead, and syncing
is a deliberate change reviewed by the owner).
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import urllib.request
from pathlib import Path

TOOLS = Path(__file__).resolve().parent


def read_ref() -> dict[str, str]:
    ref: dict[str, str] = {}
    for line in (TOOLS / "core-ref.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            ref[k.strip()] = v.strip()
    return ref


def fetch(repo: str, ref: str, path: str) -> bytes:
    url = f"https://raw.githubusercontent.com/{repo}/{ref}/{path}"
    with urllib.request.urlopen(url, timeout=30) as resp:  # nosec B310
        return resp.read()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--latest", action="store_true")
    args = parser.parse_args()
    ref = read_ref()
    local = hashlib.sha256((TOOLS / "teax.py").read_bytes()).hexdigest()
    if local != ref.get("sha256"):
        print(f"::error::tools/teax.py was edited: sha256 {local} != recorded {ref.get('sha256')}")
        return 1
    print(f"tools/teax.py matches core-ref.txt ({ref.get('commit')})")
    status = 0
    if args.online:
        commit = ref.get("commit", "")
        if not re.fullmatch(r"[0-9a-f]{40}", commit):
            print(f"::error::core-ref.txt records {commit!r}, not a commit; re-sync from a commit")
            return 1
        remote = hashlib.sha256(fetch(ref["repository"], commit, ref["path"])).hexdigest()
        if remote != local:
            print("::error::core's file at the recorded commit differs from tools/teax.py")
            return 1
        print("core has exactly this file at the recorded commit")
    if args.latest:
        latest = hashlib.sha256(fetch(ref["repository"], "main", ref["path"])).hexdigest()
        if latest != local:
            print("::warning::core's main has a newer teax.py; run tools/sync_teax.py")
        else:
            print("tools/teax.py is current with core's main")
    return status


if __name__ == "__main__":
    sys.exit(main())
