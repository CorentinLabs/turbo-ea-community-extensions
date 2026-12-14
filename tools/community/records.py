"""Strict JSON, publisher records (``publishers/<login>.json``) and ``revoked.json``."""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from community.limits import KEY_RE, MAX_REASON_LENGTH, PUBLISHER_RE, VERSION_RE
from community.text import free_text_problems

_ISO_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\Z")
PUBLISHER_FIELDS = {"github_id", "login", "key"}


class JSONProblemError(ValueError):
    pass


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise JSONProblemError(f"duplicate key {k!r}")
        out[k] = v
    return out


def _no_constants(value: str) -> Any:
    raise JSONProblemError(f"non-standard number {value}")


def loads_strict(data: bytes | str, where: str) -> Any:
    """``json.loads`` that refuses duplicate keys, NaN/Infinity and invalid UTF-8.

    Duplicate keys matter: core's json keeps the last one, so two parsers could disagree on
    what a manifest says.
    """
    try:
        text = data.decode("utf-8") if isinstance(data, bytes) else data
        return json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constants)
    except (UnicodeDecodeError, json.JSONDecodeError, JSONProblemError, RecursionError) as exc:
        raise JSONProblemError(f"{where} is not valid JSON: {exc}") from exc


def public_key_problem(value: Any) -> str | None:
    if not isinstance(value, str):
        return "key must be a base64 string"
    try:
        raw = base64.b64decode(value, validate=True)
    except ValueError:
        return "key is not valid base64"
    if len(raw) != 32 or base64.b64encode(raw).decode() != value:
        return "key must be the base64 of a 32-byte Ed25519 public key (as teax keygen prints)"
    return None


@dataclass(frozen=True)
class Publisher:
    login: str
    github_id: int
    key: str | None


def parse_publisher(data: bytes, filename_login: str) -> tuple[Publisher | None, list[str]]:
    where = f"publishers/{filename_login}.json"
    try:
        obj = loads_strict(data, where)
    except JSONProblemError as exc:
        return None, [str(exc)]
    if not isinstance(obj, dict):
        return None, [f"{where} must be an object"]
    problems = []
    extra = set(obj) - PUBLISHER_FIELDS
    if extra:
        problems.append(f"{where}: unknown fields {sorted(extra)}")
    login = obj.get("login")
    gid = obj.get("github_id")
    key = obj.get("key")
    if not isinstance(login, str) or login != filename_login or not PUBLISHER_RE.fullmatch(login):
        problems.append(f"{where}: login must equal the file name, lower-cased ({filename_login})")
    if not isinstance(gid, int) or isinstance(gid, bool) or gid <= 0:
        problems.append(f"{where}: github_id must be the account's positive numeric id")
    if key is not None:
        problem = public_key_problem(key)
        if problem:
            problems.append(f"{where}: {problem}")
    if problems:
        return None, problems
    return Publisher(login=login, github_id=gid, key=key), []


def load_publisher(repo_dir: Path, login: str) -> tuple[Publisher | None, list[str]]:
    path = repo_dir / "publishers" / f"{login}.json"
    if path.is_symlink() or not path.is_file():
        return None, [f"publishers/{login}.json is missing"]
    return parse_publisher(path.read_bytes(), login)


def _revocation_time_problem(where: str, value: Any) -> list[str]:
    if not isinstance(value, str) or not _ISO_UTC.fullmatch(value):
        return [f"{where}.revoked_at must look like 2026-12-14T10:00:00Z"]
    return []


def parse_revoked(data: bytes) -> tuple[dict[str, list[dict[str, Any]]], list[str]]:
    """Validate ``revoked.json``; return the index's ``revoked`` / ``revoked_publishers``."""
    try:
        obj = loads_strict(data, "revoked.json")
    except JSONProblemError as exc:
        return {"revoked": [], "revoked_publishers": []}, [str(exc)]
    problems: list[str] = []
    if not isinstance(obj, dict) or set(obj) != {"extensions", "publishers"}:
        return {"revoked": [], "revoked_publishers": []}, [
            "revoked.json must be an object with exactly 'extensions' and 'publishers' lists"
        ]
    revoked: list[dict[str, Any]] = []
    for i, entry in enumerate(obj.get("extensions") or []):
        where = f"revoked.json extensions[{i}]"
        if not isinstance(entry, dict) or set(entry) != {"key", "versions", "reason", "revoked_at"}:
            problems.append(f"{where} must have exactly key, versions, reason, revoked_at")
            continue
        key = entry["key"]
        versions = entry["versions"]
        if not isinstance(key, str) or not KEY_RE.fullmatch(key):
            problems.append(f"{where}.key is not an extension key")
        if versions is not None and (
            not isinstance(versions, list)
            or not versions
            or not all(isinstance(v, str) and VERSION_RE.fullmatch(v) for v in versions)
        ):
            problems.append(f"{where}.versions must be null or a non-empty list of x.y.z")
        problems += [
            f"{where}: {p}"
            for p in free_text_problems(
                "reason", entry["reason"], MAX_REASON_LENGTH, multiline=False
            )
        ]
        problems += _revocation_time_problem(where, entry["revoked_at"])
        revoked.append(dict(entry))
    revoked_publishers: list[dict[str, Any]] = []
    for i, entry in enumerate(obj.get("publishers") or []):
        where = f"revoked.json publishers[{i}]"
        required = {"publisher", "reason", "revoked_at"}
        if not isinstance(entry, dict) or not required <= set(entry) <= required | {"github_id"}:
            problems.append(
                f"{where} must have publisher, reason, revoked_at and optionally github_id"
            )
            continue
        login = entry["publisher"]
        if not isinstance(login, str) or not PUBLISHER_RE.fullmatch(login):
            problems.append(f"{where}.publisher is not a lower-cased GitHub login")
        if "github_id" in entry and (
            type(entry["github_id"]) is not int or entry["github_id"] <= 0
        ):
            problems.append(f"{where}.github_id must be a positive integer")
        problems += [
            f"{where}: {p}"
            for p in free_text_problems(
                "reason", entry["reason"], MAX_REASON_LENGTH, multiline=False
            )
        ]
        problems += _revocation_time_problem(where, entry["revoked_at"])
        revoked_publishers.append(dict(entry))
    if not isinstance(obj.get("extensions"), list) or not isinstance(obj.get("publishers"), list):
        problems.append("revoked.json: extensions and publishers must be lists")
    return {"revoked": revoked, "revoked_publishers": revoked_publishers}, problems


def is_revoked(
    revocations: dict[str, list[dict[str, Any]]], key: str, version: str, publisher: str
) -> bool:
    if any(p["publisher"] == publisher for p in revocations["revoked_publishers"]):
        return True
    for entry in revocations["revoked"]:
        if entry["key"] == key and (entry["versions"] is None or version in entry["versions"]):
            return True
    return False


def revoked_publisher_ids(repo_dir: Path, revocations: dict[str, list[dict[str, Any]]]) -> set[int]:
    """Account ids of revoked publishers: the ``github_id`` an entry carries, and the one the
    revoked login's publisher record on ``main`` holds. A revoked person who renames their
    account or registers under a new login keeps the same id."""
    ids: set[int] = set()
    for entry in revocations["revoked_publishers"]:
        if type(entry.get("github_id")) is int:
            ids.add(entry["github_id"])
        publisher, _ = load_publisher(repo_dir, entry["publisher"])
        if publisher is not None:
            ids.add(publisher.github_id)
    return ids


def index_revocations(revocations: dict[str, list[dict[str, Any]]]) -> dict[str, list]:
    """The revocation lists as the index carries them (contract §3: no ``github_id``)."""
    return {
        "revoked": [dict(e) for e in revocations["revoked"]],
        "revoked_publishers": [
            {k: e[k] for k in ("publisher", "reason", "revoked_at")}
            for e in revocations["revoked_publishers"]
        ],
    }
