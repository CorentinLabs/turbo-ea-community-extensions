"""Rate and volume limits on submissions (numbers in ``limits.py``)."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from community.github import GitHub, parse_time
from community.limits import (
    MAX_LISTINGS_PER_PUBLISHER,
    MAX_MERGED_SUBMISSIONS_PER_WEEK,
    MAX_OPEN_SUBMISSIONS,
    MIN_ACCOUNT_AGE_DAYS,
)
from community.ownership import changed_paths, is_submission_path
from community.records import JSONProblemError, loads_strict


def account_problems(api: GitHub, login: str, author_id: int, now: datetime) -> list[str]:
    user = api.get_user(login)
    problems = []
    if user.get("id") != author_id:
        problems.append("the pull request's author id does not match the account")
    if user.get("type") != "User":
        problems.append("submissions come from personal GitHub accounts, not bots or organisations")
    created = user.get("created_at")
    if not created or now - parse_time(created) < timedelta(days=MIN_ACCOUNT_AGE_DAYS):
        problems.append(f"the GitHub account must be at least {MIN_ACCOUNT_AGE_DAYS} days old")
    return problems


def rate_problems(
    api: GitHub, repo: str, author_login: str, author_id: int, pr_number: int, now: datetime
) -> list[str]:
    problems = []
    since = now - timedelta(days=7)
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]){0,38}", author_login):
        return [f"the login {author_login!r} is not a GitHub login"]
    # Counted by the search API (one request), so merges cannot be pushed out of sight by a
    # flood of other closed pull requests. This pull request is open, so it never counts.
    merged = api.count_merged_by(repo, author_login, since)
    if merged >= MAX_MERGED_SUBMISSIONS_PER_WEEK:
        problems.append(
            f"at most {MAX_MERGED_SUBMISSIONS_PER_WEEK} pull requests per author are merged in "
            "any 7 days; try again later"
        )
    others = [
        p
        for p in api.list_open_pulls(repo)
        if (p.get("user") or {}).get("id") == author_id and p.get("number") != pr_number
    ]
    open_submissions = [
        p
        for p in others
        if any(is_submission_path(x) for x in changed_paths(api.list_pull_files(repo, p["number"])))
    ]
    if len(open_submissions) >= MAX_OPEN_SUBMISSIONS:
        numbers = ", ".join(f"#{p['number']}" for p in open_submissions)
        problems.append(
            f"one open submission per author at a time; close or finish {numbers} first"
        )
    return problems


def _name_key(name: Any) -> str:
    return unicodedata.normalize("NFKC", str(name)).casefold().strip()


def listing_names(repo_dir: Path, *, exclude_login: str | None = None) -> dict[str, str]:
    """``{normalised listing name: key}`` for every extension in a checkout."""
    names: dict[str, str] = {}
    root = repo_dir / "extensions"
    if not root.is_dir():
        return names
    for manifest_path in sorted(root.glob("*/*/extension.json")):
        login = manifest_path.parent.parent.name
        if manifest_path.is_symlink() or login == exclude_login:
            continue
        try:
            manifest = loads_strict(manifest_path.read_bytes(), str(manifest_path))
        except JSONProblemError:
            continue
        if isinstance(manifest, dict) and isinstance(manifest.get("name"), str):
            names.setdefault(_name_key(manifest["name"]), str(manifest.get("key")))
    return names


def volume_problems(
    base_dir: Path, pr_dir: Path, login: str, manifests: dict[str, dict[str, Any]]
) -> list[str]:
    """Listings per publisher, and names already taken by another listing."""
    problems = []
    own = pr_dir / "extensions" / login
    count = len([p for p in own.iterdir() if p.is_dir()]) if own.is_dir() else 0
    if count > MAX_LISTINGS_PER_PUBLISHER:
        problems.append(f"at most {MAX_LISTINGS_PER_PUBLISHER} listings per publisher ({count})")
    taken = listing_names(base_dir, exclude_login=login)
    own_seen: dict[str, str] = {}
    for folder in sorted(own.iterdir()) if own.is_dir() else []:
        path = folder / "extension.json"
        if not path.is_file() or path.is_symlink():
            continue
        try:
            manifest = manifests.get(folder.name) or loads_strict(path.read_bytes(), str(path))
        except JSONProblemError:
            continue
        if not isinstance(manifest, dict):
            continue
        key = _name_key(manifest.get("name", ""))
        if key in taken:
            problems.append(
                f"{folder.name}: the name {manifest.get('name')!r} is already used by {taken[key]}"
            )
        if key in own_seen:
            problems.append(f"{folder.name}: same name as your listing {own_seen[key]}")
        own_seen[key] = folder.name
    return problems
