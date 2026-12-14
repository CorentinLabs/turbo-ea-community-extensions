"""Heuristics for minified or obfuscated source (author-signed tier).

Submitted code is reviewed by whoever trusts the author, so it must be readable. A file is
refused when any of these hold (thresholds in ``limits.py``):

- a line longer than ``MAX_LINE_LENGTH`` characters (minifiers put a whole file on a few
  lines);
- an average line length above ``MAX_AVERAGE_LINE_LENGTH`` in a file of at least
  ``AVERAGE_LINE_FLOOR_BYTES``;
- a run of ``MAX_OPAQUE_RUN`` or more base64/hex-alphabet characters with no space (an
  embedded blob that is decoded at run time);
- character entropy above ``MAX_FILE_ENTROPY`` bits per character in a file of at least
  ``ENTROPY_FLOOR_BYTES`` (readable code sits around 4.2 to 5.0);
- more than 20 ``\\xNN`` / ``\\uNNNN`` escapes on one line (string-encoded payloads).

These are heuristics. A false positive is fixed by formatting the file normally; there is no
override, because an override is what an obfuscator would ask for.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from community.limits import (
    AVERAGE_LINE_FLOOR_BYTES,
    ENTROPY_FLOOR_BYTES,
    MAX_AVERAGE_LINE_LENGTH,
    MAX_FILE_ENTROPY,
    MAX_LINE_LENGTH,
    MAX_OPAQUE_RUN,
)

CHECKED_SUFFIXES = (".py", ".js", ".mjs", ".cjs", ".css")
_OPAQUE = re.compile(rf"[A-Za-z0-9+/=_\-]{{{MAX_OPAQUE_RUN},}}")
_ESCAPES = re.compile(r"\\x[0-9a-fA-F]{2}|\\u[0-9a-fA-F]{4}")


def entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = Counter(text)
    n = len(text)
    return -sum(c / n * math.log2(c / n) for c in counts.values())


def obfuscation_problems(rel: str, text: str) -> list[str]:
    if not rel.endswith(CHECKED_SUFFIXES):
        return []
    problems: list[str] = []
    lines = text.splitlines() or [""]
    longest = max(len(line) for line in lines)
    if longest > MAX_LINE_LENGTH:
        problems.append(
            f"{rel}: a line of {longest} characters (at most {MAX_LINE_LENGTH}); "
            "minified code is not accepted, commit readable source"
        )
    size = len(text.encode("utf-8"))
    if size >= AVERAGE_LINE_FLOOR_BYTES:
        average = sum(len(line) for line in lines) / len(lines)
        if average > MAX_AVERAGE_LINE_LENGTH:
            problems.append(f"{rel}: average line length {average:.0f} looks minified")
    if _OPAQUE.search(text):
        problems.append(
            f"{rel}: contains an opaque run of {MAX_OPAQUE_RUN}+ base64/hex characters "
            "(embedded blob)"
        )
    if size >= ENTROPY_FLOOR_BYTES:
        bits = entropy(text)
        if bits > MAX_FILE_ENTROPY:
            problems.append(f"{rel}: character entropy {bits:.2f} bits looks obfuscated")
    for lineno, line in enumerate(lines, 1):
        if len(_ESCAPES.findall(line)) > 20:
            problems.append(f"{rel}:{lineno}: string built from character escapes")
            break
    return problems
