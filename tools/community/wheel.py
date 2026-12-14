"""Wheels inside an author-signed bundle, compared with the committed source.

Core installs a wheel by unzipping it onto ``sys.path`` and accepts only file names ending in
``py3-none-any.whl``; an extension may ship extra pure-Python dependency wheels beside its
own (``installer.py``). This module mirrors that and proves where each wheel came from:

- the extension's **own** wheel (its distribution name is ``[project].name`` of
  ``backend/pyproject.toml``) may hold only wheel metadata and ``.py`` files byte-equal to
  the committed source under ``backend/`` (or ``backend/src/``);
- every **other** wheel is a third-party dependency: it must be pinned with its sha256 in
  ``backend/requirements.txt`` (which OSV-Scanner then reads) and be byte-for-byte the file
  PyPI publishes under that name.

All wheels: no ``.pth`` file, no ``.data`` section, no native or compiled file, a ``RECORD``
whose hashes match. Nothing is installed or imported.
"""

from __future__ import annotations

import base64
import hashlib
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from community.archive import read_zip

WHEEL_NAME_RE = re.compile(
    r"^(?P<dist>[A-Za-z0-9](?:[A-Za-z0-9._]*[A-Za-z0-9])?)-(?P<version>[A-Za-z0-9_.!+]+)"
    r"(?:-(?P<build>\d[A-Za-z0-9_]*))?-py3-none-any\.whl\Z"
)
NATIVE_SUFFIXES = (
    ".so",
    ".pyd",
    ".dll",
    ".dylib",
    ".exe",
    ".a",
    ".lib",
    ".o",
    ".obj",
    ".pyc",
    ".pyo",
    ".bin",
    ".node",
    ".wasm",
)
OWN_DIST_INFO_FILES = {"METADATA", "WHEEL", "RECORD", "top_level.txt"}
OWN_DIST_INFO_PREFIXES = ("licenses/", "LICENSE", "NOTICE", "AUTHORS", "COPYING")
_REQ_LINE = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)==(?P<version>[A-Za-z0-9_.!+]+)\Z")
_HASH = re.compile(r"--hash=sha256:([0-9a-f]{64})")


class PackageIndex(Protocol):
    """Where a third-party wheel's published digest is looked up (PyPI in production)."""

    def file_sha256(self, project: str, version: str, filename: str) -> str | None: ...


def normalize_dist(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


@dataclass
class Requirement:
    name: str
    version: str
    hashes: set[str]


def parse_requirements(text: str) -> tuple[list[Requirement], list[str]]:
    """``name==version --hash=sha256:…`` lines (pip-compile --generate-hashes output)."""
    problems: list[str] = []
    reqs: list[Requirement] = []
    joined = re.sub(r"\\\n", " ", text)
    for lineno, raw in enumerate(joined.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        head, *rest = line.split()
        m = _REQ_LINE.fullmatch(head)
        hashes = set(_HASH.findall(" ".join(rest)))
        others = [t for t in rest if not t.startswith("--hash=sha256:")]
        if not m or others:
            problems.append(
                f"backend/requirements.txt line {lineno}: expected 'name==version "
                "--hash=sha256:<hex>' and nothing else"
            )
            continue
        if not hashes:
            problems.append(f"backend/requirements.txt: {head} has no --hash=sha256")
            continue
        reqs.append(Requirement(normalize_dist(m["name"]), m["version"], hashes))
    return reqs, problems


def own_distribution(backend_dir: Path) -> str | None:
    pyproject = backend_dir / "pyproject.toml"
    if not pyproject.is_file():
        return None
    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        return None
    name = (data.get("project") or {}).get("name")
    return normalize_dist(name) if isinstance(name, str) else None


def _record_problems(label: str, members: dict[str, bytes], dist_info: str) -> list[str]:
    record_name = f"{dist_info}/RECORD"
    record = members.get(record_name)
    if record is None:
        return [f"{label}: no {record_name}"]
    problems: list[str] = []
    listed: set[str] = set()
    for line in record.decode("utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        parts = line.rsplit(",", 2)
        if len(parts) != 3:
            problems.append(f"{label}: malformed RECORD line {line!r}")
            continue
        path, digest, _size = parts
        listed.add(path)
        if path == record_name:
            continue
        if path not in members:
            problems.append(f"{label}: RECORD lists {path!r}, which is not in the wheel")
            continue
        algo, _, value = digest.partition("=")
        if algo != "sha256":
            problems.append(f"{label}: RECORD entry {path!r} is not sha256")
            continue
        actual = base64.urlsafe_b64encode(hashlib.sha256(members[path]).digest()).rstrip(b"=")
        if actual.decode() != value:
            problems.append(f"{label}: RECORD hash mismatch for {path!r}")
    unlisted = sorted(set(members) - listed)
    if unlisted:
        problems.append(f"{label}: members not in RECORD: {unlisted[:5]}")
    return problems


def wheel_problems(
    filename: str,
    data: bytes,
    backend_dir: Path,
    requirements: list[Requirement],
    index: PackageIndex | None,
) -> tuple[str, list[str]]:
    """Return ``(kind, problems)`` where kind is ``own``, ``dependency`` or ``invalid``."""
    label = f"wheel {filename}"
    m = WHEEL_NAME_RE.fullmatch(filename)
    if not m:
        return "invalid", [f"{label}: only pure-Python '*-py3-none-any.whl' wheels are accepted"]
    dist = normalize_dist(m["dist"])
    version = m["version"]
    members, problems = read_zip(data, label)
    if problems:
        return "invalid", problems

    tops = {name.split("/", 1)[0] for name in members}
    dist_infos = sorted(t for t in tops if t.endswith(".dist-info"))
    if len(dist_infos) != 1:
        return "invalid", [
            f"{label}: expected exactly one .dist-info directory, found {dist_infos}"
        ]
    dist_info = dist_infos[0]
    for name in members:
        lower = name.lower()
        top = name.split("/", 1)[0]
        if top.endswith(".data"):
            problems.append(f"{label}: has a .data section ({name}); not accepted")
        if lower.endswith(".pth"):
            problems.append(f"{label}: contains a .pth file ({name})")
        if lower.endswith(NATIVE_SUFFIXES):
            problems.append(f"{label}: contains a native or compiled file ({name})")
    wheel_meta = members.get(f"{dist_info}/WHEEL", b"").decode("utf-8", errors="replace")
    if "Root-Is-Purelib: true" not in wheel_meta:
        problems.append(f"{label}: WHEEL does not declare Root-Is-Purelib: true")
    problems += _record_problems(label, members, dist_info)

    own = own_distribution(backend_dir)
    if own is not None and dist == own:
        for name, content in members.items():
            if name.startswith(dist_info + "/"):
                rel = name[len(dist_info) + 1 :]
                if rel not in OWN_DIST_INFO_FILES and not rel.startswith(OWN_DIST_INFO_PREFIXES):
                    problems.append(f"{label}: unexpected metadata file {name}")
                continue
            if not name.endswith(".py"):
                problems.append(
                    f"{label}: {name} is not a .py file; the own wheel holds only source"
                )
                continue
            candidates = [backend_dir / name, backend_dir / "src" / name]
            source = next((c for c in candidates if c.is_file() and not c.is_symlink()), None)
            if source is None:
                problems.append(f"{label}: {name} has no committed source under backend/")
            elif source.read_bytes() != content:
                problems.append(f"{label}: {name} differs from the committed backend source")
        return "own", problems

    digest = hashlib.sha256(data).hexdigest()
    pinned = [r for r in requirements if r.name == dist and r.version == version]
    if not pinned:
        problems.append(
            f"{label}: a dependency wheel must be pinned as {m['dist']}=={version} with its "
            "sha256 in backend/requirements.txt"
        )
    elif digest not in pinned[0].hashes:
        problems.append(f"{label}: sha256 {digest} is not the hash pinned in requirements.txt")
    if index is None:
        problems.append(f"{label}: cannot check the dependency against PyPI (no index)")
    else:
        published = index.file_sha256(m["dist"], version, filename)
        if published is None:
            problems.append(f"{label}: PyPI publishes no file {filename} for {dist} {version}")
        elif published != digest:
            problems.append(f"{label}: differs from the file PyPI publishes under that name")
    return "dependency", problems
