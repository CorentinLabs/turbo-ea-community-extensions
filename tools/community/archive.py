"""Reading zip archives (``.teax`` bundles and wheels) without trusting them.

Everything is read into memory, member by member, after the central directory has been
checked; nothing is ever extracted to disk.
"""

from __future__ import annotations

import io
import stat
import zipfile
from collections.abc import Callable
from pathlib import PurePosixPath

from community.limits import (
    MAX_ARCHIVE_MEMBER_BYTES,
    MAX_ARCHIVE_MEMBERS,
    MAX_ARCHIVE_UNPACKED_BYTES,
    MAX_COMPRESSION_RATIO,
    RATIO_FLOOR_BYTES,
)

ARCHIVE_SUFFIXES = (
    ".zip",
    ".whl",
    ".teax",
    ".jar",
    ".war",
    ".egg",
    ".tar",
    ".tgz",
    ".gz",
    ".bz2",
    ".xz",
    ".zst",
    ".7z",
    ".rar",
    ".cab",
    ".apk",
)
ARCHIVE_MAGIC = (
    b"PK\x03\x04",
    b"PK\x05\x06",
    b"PK\x07\x08",
    b"\x1f\x8b",
    b"BZh",
    b"\xfd7zXZ\x00",
    b"7z\xbc\xaf\x27\x1c",
    b"Rar!\x1a\x07",
    b"\x28\xb5\x2f\xfd",
    b"MSCF",
)


def looks_like_archive(name: str, data: bytes) -> bool:
    if name.lower().endswith(ARCHIVE_SUFFIXES):
        return True
    if any(data.startswith(m) for m in ARCHIVE_MAGIC):
        return True
    return len(data) > 262 and data[257:262] == b"ustar"


def member_name_problem(name: str) -> str | None:
    """Why ``name`` is not a safe relative member path, or None."""
    if not name:
        return "empty member name"
    if any(ord(c) < 32 or c == "\x7f" for c in name):
        return f"member name with a control character: {name!r}"
    if "\\" in name:
        return f"member name with a backslash: {name!r}"
    if name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        return f"absolute member path: {name!r}"
    parts = PurePosixPath(name.rstrip("/")).parts
    if not parts or any(p in ("..", ".") for p in parts) or "//" in name:
        return f"path traversal in member name: {name!r}"
    return None


class ArchiveError(ValueError):
    pass


def read_zip(
    data: bytes,
    label: str,
    *,
    nested_ok: Callable[[str], bool] = lambda _name: False,
    max_members: int = MAX_ARCHIVE_MEMBERS,
    max_unpacked: int = MAX_ARCHIVE_UNPACKED_BYTES,
) -> tuple[dict[str, bytes], list[str]]:
    """Return ``({member: bytes}, problems)``.

    The member dict is empty whenever a problem was found before reading, so callers never
    look at the content of an archive that failed a structural check.
    """
    problems: list[str] = []
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        return {}, [f"{label}: not a readable zip archive ({exc})"]
    with zf:
        infos = zf.infolist()
        if len(infos) > max_members:
            return {}, [f"{label}: {len(infos)} members (at most {max_members})"]
        if infos and min(i.header_offset for i in infos) != 0:
            problems.append(f"{label}: data before the first zip member (polyglot file)")
        seen: set[str] = set()
        seen_folded: set[str] = set()
        total = 0
        for info in infos:
            name = info.filename
            problem = member_name_problem(name)
            if problem:
                problems.append(f"{label}: {problem}")
                continue
            if name in seen:
                problems.append(f"{label}: duplicate member name {name!r}")
            elif name.casefold() in seen_folded:
                problems.append(f"{label}: member names differ only by case: {name!r}")
            seen.add(name)
            seen_folded.add(name.casefold())
            mode = (info.external_attr >> 16) & 0xFFFF
            if mode and stat.S_ISLNK(mode):
                problems.append(f"{label}: symbolic link member {name!r}")
            elif mode and stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR):
                problems.append(f"{label}: special file member {name!r}")
            if info.flag_bits & 0x1:
                problems.append(f"{label}: encrypted member {name!r}")
            if info.is_dir():
                continue
            if info.file_size > MAX_ARCHIVE_MEMBER_BYTES:
                problems.append(f"{label}: member {name!r} unpacks to {info.file_size} bytes")
            if info.file_size >= RATIO_FLOOR_BYTES and info.file_size > MAX_COMPRESSION_RATIO * max(
                info.compress_size, 1
            ):
                problems.append(
                    f"{label}: member {name!r} has a compression ratio above "
                    f"{MAX_COMPRESSION_RATIO}:1 (zip bomb?)"
                )
            total += info.file_size
        if total > max_unpacked:
            problems.append(f"{label}: unpacks to {total} bytes (at most {max_unpacked})")
        if problems:
            return {}, problems

        members: dict[str, bytes] = {}
        for info in infos:
            if info.is_dir():
                continue
            try:
                with zf.open(info) as fh:
                    # Read one byte past the declared size: a header that lies is caught.
                    content = fh.read(info.file_size + 1)
            except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError) as exc:
                return {}, [f"{label}: member {info.filename!r} cannot be read ({exc})"]
            if len(content) != info.file_size:
                return {}, [f"{label}: member {info.filename!r} is not the size its header says"]
            if looks_like_archive(info.filename, content) and not nested_ok(info.filename):
                problems.append(f"{label}: nested archive {info.filename!r}")
            members[info.filename] = content
        if problems:
            return {}, problems
        return members, []
