"""Print pip-audit ``--ignore-vuln`` arguments for the unexpired entries of osv-scanner.toml.

One list of accepted findings serves both scanners; an entry past its ``ignoreUntil`` is left
out, so the finding fails the audit again.
"""

from __future__ import annotations

import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path


def ignore_args(config: Path, now: datetime) -> list[str]:
    data = tomllib.loads(config.read_text(encoding="utf-8"))
    args: list[str] = []
    for entry in data.get("IgnoredVulns", []):
        until = entry.get("ignoreUntil")
        if not isinstance(until, datetime) or until.tzinfo is None:
            raise SystemExit(f"{entry.get('id')}: ignoreUntil must be a UTC date-time")
        if not entry.get("reason"):
            raise SystemExit(f"{entry.get('id')}: every accepted finding needs a reason")
        if until > now:
            args += ["--ignore-vuln", str(entry["id"])]
    return args


if __name__ == "__main__":
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "tools/osv-scanner.toml")
    print(" ".join(ignore_args(path, datetime.now(UTC))))
