"""Build ``index.json`` and ``bundles/`` for the ``dist`` branch from ``main``.

For each extension folder on ``main`` the newest version is published only when

- the newest first-parent commit of ``main`` that touched the folder is at least 72 hours
  old by its **committer** date (GitHub sets it when it squash-merges; an author date is
  whatever the submitter's git said, so it is never used),
- the folder still passes every validator,
- neither the version, the extension nor the publisher is revoked,
- its listing name was not taken first by another extension, and the publisher has not
  reached the listing cap.

Otherwise the entry already in the previous index (an older version, whose bundle is already
on ``dist``) is kept when it is not revoked. Published bundle files are never rewritten.

Failures are of two kinds. One extension that cannot be built (a bundle that does not verify,
an immutable file with new bytes, an unexpected exception while handling it) is *skipped*:
it gets a notice, keeps its previous entry if it has one, and every other extension still
publishes. A failure outside any one extension (an invalid ``revoked.json``, a signing key
that does not match, unreadable git history, an index pointing at a bundle that is not on
disk) is an *error*: nothing is written and the command exits non-zero, so nothing is pushed.

Every file is written atomically (a temporary file in the same folder, then ``os.replace``),
bundles first and ``index.json`` (which carries the revocation lists) last.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess  # nosec B404
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from community import teaxlib
from community.antispam import _name_key
from community.extension import Extension, validate_extension, verify_signed_bundle
from community.limits import (
    COMMUNITY_KEY_ID,
    INDEX_FORMAT,
    INDEX_FORMAT_VERSION,
    MAX_INDEX_ENTRIES,
    MAX_LISTINGS_PER_PUBLISHER,
    PUBLISH_DELAY_SECONDS,
    PUBLISHER_RE,
    TIER_DATA,
)
from community.records import (
    JSONProblemError,
    Publisher,
    is_revoked,
    load_publisher,
    loads_strict,
    parse_revoked,
)
from community.text import listing_summary
from community.wheel import PackageIndex

DATA_BUNDLE_FILES = ("extension.json", "CHANGELOG.md", "LICENSE", "README.md")


def iso(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _git(repo: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TZ")}
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    try:
        out = subprocess.run(  # nosec B603 B607
            ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, env=env
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", "") or str(exc)
        raise PublishError(f"cannot read the history of main: {str(detail).strip()[:300]}") from exc
    return out.stdout


def last_change(repo: Path, rel: str) -> tuple[str, int] | None:
    """(commit, committer unix time) of the newest first-parent commit touching ``rel``."""
    out = _git(repo, "log", "--first-parent", "-1", "--format=%H %ct", "HEAD", "--", rel).strip()
    if not out:
        return None
    sha, ts = out.split()
    return sha, int(ts)


def first_change(repo: Path, rel: str) -> int | None:
    out = _git(repo, "log", "--first-parent", "--format=%ct", "HEAD", "--", rel).split()
    return int(out[-1]) if out else None


@dataclass
class Result:
    index: dict[str, Any] = field(default_factory=dict)
    changed: bool = False
    notices: list[str] = field(default_factory=list)
    #: One extension could not be built; it was skipped and the run went on.
    skipped: list[str] = field(default_factory=list)
    #: The run itself failed: nothing was written.
    errors: list[str] = field(default_factory=list)


class PublishError(Exception):
    """A failure outside any one extension: nothing may be written."""


def write_atomic(path: Path, data: bytes) -> None:
    """Write ``data`` to ``path`` through a temporary file in the same folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


@dataclass
class Candidate:
    ext: Extension
    publisher: Publisher
    introduced: int
    changed_at: int
    problems: list[str]


def _load_previous(dist_dir: Path) -> dict[str, Any]:
    path = dist_dir / "index.json"
    if not path.is_file():
        return {}
    try:
        data = loads_strict(path.read_bytes(), "previous index.json")
    except JSONProblemError:
        return {}
    return data if isinstance(data, dict) else {}


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _entry(ext: Extension, publisher: Publisher, data: bytes, published_at: str) -> dict[str, Any]:
    m = ext.manifest
    return {
        "key": ext.key,
        "tier": ext.tier,
        "publisher": ext.login,
        "name": m["name"],
        "summary": listing_summary(m),
        "description": m["description"],
        "version": ext.version,
        "core_min": str((m.get("core") or {}).get("min", "")),
        "capabilities": list(m.get("capabilities") or []),
        "sha256": _sha256(data),
        "size": len(data),
        "published_at": published_at,
        "publisher_key": None if ext.tier == TIER_DATA else publisher.key,
    }


def pack_data_bundle(ext: Extension, signing_key: str, out: Path) -> list[str]:
    """Pack and sign a data bundle with the community key, from an allow-listed copy.

    The private key stays in memory: it is handed to teax's ``pack`` as an argument object,
    never written to disk or put in the environment.
    """
    with tempfile.TemporaryDirectory(prefix="community-stage-") as tmp:
        stage = Path(tmp) / ext.name
        stage.mkdir()
        for rel in DATA_BUNDLE_FILES:
            if (ext.path / rel).is_file():
                shutil.copyfile(ext.path / rel, stage / rel)
        for rel in ext.files:
            if rel.startswith("content/"):
                (stage / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ext.path / rel, stage / rel)
        args = argparse.Namespace(
            source_dir=str(stage),
            key=signing_key,
            key_file=None,
            key_id=COMMUNITY_KEY_ID,
            out=str(out),
        )
        captured = io.StringIO()
        try:
            with contextlib.redirect_stdout(captured), contextlib.redirect_stderr(captured):
                teaxlib.teax().cmd_pack(args)
        except SystemExit:
            return [f"{ext.key}: teax pack failed: {captured.getvalue().strip()[-500:]}"]
    return []


def _data_bundle(
    ext: Extension,
    target: Path,
    signing_key: str | None,
    public_key: str | None,
    previous: dict[str, Any] | None,
    result: Result,
) -> bytes | None:
    label = f"bundles/{ext.key}/{target.name}"
    if target.exists():
        data = target.read_bytes()
        if public_key:
            manifest, _raw, _members, problems = verify_signed_bundle(data, public_key, label)
            if problems or manifest is None:
                result.skipped += problems or [f"{label}: does not verify"]
                return None
            if manifest.get("key") != ext.key or manifest.get("version") != ext.version:
                result.skipped.append(f"{label}: is not {ext.key} {ext.version}")
                return None
            if signing_key:
                with tempfile.TemporaryDirectory(prefix="community-rebuild-") as tmp:
                    rebuilt = Path(tmp) / "rebuilt.teax"
                    errors = pack_data_bundle(ext, signing_key, rebuilt)
                    if errors:
                        result.skipped += errors
                        return None
                    fresh, _r, _m, _p = verify_signed_bundle(
                        rebuilt.read_bytes(), public_key, label
                    )
                if fresh is None or fresh.get("files") != manifest.get("files"):
                    result.skipped.append(
                        f"{label}: already published with different content for the same "
                        "version; a published version is immutable (raise the version)"
                    )
                    return None
            return data
        if (
            previous
            and previous.get("version") == ext.version
            and previous.get("sha256") == _sha256(data)
        ):
            return data
        result.notices.append(f"{ext.key}: cannot verify {label} without the community public key")
        return None
    if not signing_key:
        result.notices.append(
            f"{ext.key} {ext.version}: data bundle NOT built because COMMUNITY_SIGNING_KEY is "
            "not available to this run"
        )
        return None
    with tempfile.TemporaryDirectory(prefix="community-pack-") as tmp:
        built = Path(tmp) / target.name
        errors = pack_data_bundle(ext, signing_key, built)
        if errors:
            result.skipped += errors
            return None
        data = built.read_bytes()
    manifest, _raw, members, problems = verify_signed_bundle(data, str(public_key), label)
    if problems or manifest is None:
        result.skipped += problems or [f"{label}: freshly packed bundle does not verify"]
        return None
    allowed = {"CHANGELOG.md", "LICENSE", "README.md"}
    stray = [n for n in members if n not in allowed and not n.startswith("content/")]
    if stray:
        result.skipped.append(f"{label}: unexpected members {stray}")
        return None
    write_atomic(target, data)
    return data


def _code_bundle(ext: Extension, target: Path, result: Result) -> bytes | None:
    source = ext.path / ext.bundle_rel
    data = source.read_bytes()
    if target.exists():
        if target.read_bytes() != data:
            result.skipped.append(
                f"bundles/{ext.key}/{target.name}: already published with different bytes; a "
                "published version is immutable (the author must raise the version)"
            )
            return None
        return data
    write_atomic(target, data)
    return data


def _keep_previous(
    key: str, previous: dict[str, Any] | None, dist_dir: Path, revocations: dict, result: Result
) -> dict[str, Any] | None:
    if not previous:
        return None
    if is_revoked(revocations, key, previous["version"], previous["publisher"]):
        return None
    path = dist_dir / "bundles" / key / f"{key}-{previous['version']}.teax"
    if not path.is_file() or _sha256(path.read_bytes()) != previous.get("sha256"):
        result.skipped.append(f"{key}: previous bundle missing or changed on dist; entry dropped")
        return None
    return previous


def publish(
    repo_dir: Path,
    dist_dir: Path,
    now: datetime,
    *,
    signing_key: str | None,
    public_key: str | None,
    package_index: PackageIndex | None,
) -> Result:
    result = Result()
    try:
        _publish(repo_dir, dist_dir, now, signing_key, public_key, package_index, result)
    except PublishError as exc:
        result.errors.append(str(exc))
    if result.errors:
        result.changed = False
    return result


def _publish(
    repo_dir: Path,
    dist_dir: Path,
    now: datetime,
    signing_key: str | None,
    public_key: str | None,
    package_index: PackageIndex | None,
    result: Result,
) -> None:
    revoked_path = repo_dir / "revoked.json"
    revocations, rev_problems = parse_revoked(
        revoked_path.read_bytes() if revoked_path.is_file() else b""
    )
    if rev_problems:
        result.errors += rev_problems
        result.errors.append("revoked.json is invalid: nothing was published")
        return
    if signing_key:
        try:
            derived = teaxlib.public_key_of(signing_key)
        except ValueError:
            result.errors.append("COMMUNITY_SIGNING_KEY is not a base64 Ed25519 private key")
            return
        if public_key and derived != public_key:
            result.errors.append(
                "COMMUNITY_SIGNING_KEY does not match tools/community-public-key.txt: nothing "
                "was published"
            )
            return
        public_key = derived

    prev_index = _load_previous(dist_dir)
    prev_entries = {
        e["key"]: e
        for e in prev_index.get("extensions") or []
        if isinstance(e, dict) and "key" in e
    }

    candidates: list[Candidate] = []
    root = repo_dir / "extensions"
    for login_dir in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
        login = login_dir.name
        if not PUBLISHER_RE.match(login):
            result.notices.append(f"extensions/{login}: not a publisher name, skipped")
            continue
        publisher, problems = load_publisher(repo_dir, login)
        if publisher is None:
            result.notices.append(f"extensions/{login}: skipped ({'; '.join(problems)})")
            continue
        for ext_dir in sorted(p for p in login_dir.iterdir() if p.is_dir()):
            rel = ext_dir.relative_to(repo_dir).as_posix()
            change = last_change(repo_dir, rel)
            introduced = first_change(repo_dir, rel)
            if change is None or introduced is None:
                continue
            try:
                ext, problems = validate_extension(
                    ext_dir, login, publisher, package_index=package_index
                )
            except Exception as exc:  # noqa: BLE001 - one extension must not stop the run
                result.skipped.append(f"{rel}: skipped, could not be checked ({exc!r:.200})")
                continue
            if ext is None:
                result.notices.append(f"{rel}: skipped ({'; '.join(problems[:3])})")
                continue
            candidates.append(Candidate(ext, publisher, introduced, change[1], problems))

    candidates.sort(key=lambda c: (c.introduced, c.ext.key))
    taken: dict[str, str] = {}
    per_publisher: dict[str, int] = {}
    entries: dict[str, dict[str, Any]] = {}
    for c in candidates:
        ext = c.ext
        previous = prev_entries.get(ext.key)
        if any(p["publisher"] == ext.login for p in revocations["revoked_publishers"]):
            continue
        reasons = list(c.problems)
        name_key = _name_key(ext.manifest.get("name", ""))
        if taken.get(name_key, ext.key) != ext.key:
            reasons.append(f"name already used by {taken[name_key]}")
        per_publisher[ext.login] = per_publisher.get(ext.login, 0) + 1
        if per_publisher[ext.login] > MAX_LISTINGS_PER_PUBLISHER:
            reasons.append("publisher listing cap reached")
        if not reasons:
            taken[name_key] = ext.key
        age = int(now.timestamp()) - c.changed_at
        if age < PUBLISH_DELAY_SECONDS:
            reasons.append(f"waiting: {age // 3600} h of the 72 h since the last change on main")
        if is_revoked(revocations, ext.key, ext.version, ext.login):
            reasons.append(f"version {ext.version} is revoked")
        entry = None
        if not reasons:
            target = dist_dir / "bundles" / ext.key / f"{ext.key}-{ext.version}.teax"
            try:
                if ext.tier == TIER_DATA:
                    data = _data_bundle(ext, target, signing_key, public_key, previous, result)
                else:
                    data = _code_bundle(ext, target, result)
            except PublishError:
                raise
            except Exception as exc:  # noqa: BLE001 - one extension must not stop the run
                result.skipped.append(f"{ext.key} {ext.version}: build failed ({exc!r:.200})")
                data = None
            if data is not None:
                published_at = (
                    previous["published_at"]
                    if previous and previous.get("version") == ext.version
                    else iso(now)
                )
                entry = _entry(ext, c.publisher, data, published_at)
        else:
            result.notices.append(
                f"{ext.key} {ext.version}: not published ({'; '.join(reasons[:3])})"
            )
        if entry is None:
            entry = _keep_previous(ext.key, previous, dist_dir, revocations, result)
            if entry is not None:
                result.notices.append(f"{ext.key}: keeping published version {entry['version']}")
        if entry is not None:
            entries[ext.key] = entry

    extensions = [entries[k] for k in sorted(entries)][:MAX_INDEX_ENTRIES]
    index = {
        "format": INDEX_FORMAT,
        "format_version": INDEX_FORMAT_VERSION,
        "generated_at": iso(now),
        "extensions": extensions,
        "revoked": revocations["revoked"],
        "revoked_publishers": revocations["revoked_publishers"],
    }
    comparable = {k: v for k, v in index.items() if k != "generated_at"}
    previous_comparable = {k: v for k, v in prev_index.items() if k != "generated_at"}
    changed = comparable != previous_comparable
    if changed:
        _check_bundles_on_disk(dist_dir, extensions)
        text = json.dumps(index, indent=2, ensure_ascii=False) + "\n"
        write_atomic(dist_dir / "index.json", text.encode("utf-8"))
    result.changed = changed
    result.index = index if changed else prev_index


def _check_bundles_on_disk(dist_dir: Path, extensions: list[dict[str, Any]]) -> None:
    """Every entry's bundle must be on disk with the recorded hash and size, or nothing is
    written: an index must never point at a file the dist branch does not hold."""
    for e in extensions:
        path = dist_dir / "bundles" / e["key"] / f"{e['key']}-{e['version']}.teax"
        if not path.is_file():
            raise PublishError(f"internal: {path.name} is in the index but not on disk")
        data = path.read_bytes()
        if _sha256(data) != e["sha256"] or len(data) != e["size"]:
            raise PublishError(f"internal: {path.name} does not match its index entry")


def read_public_key_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            return line
    return None
