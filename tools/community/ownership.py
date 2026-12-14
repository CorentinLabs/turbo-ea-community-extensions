"""Which paths a pull request touches, and whether that makes it a submission.

A submission touches only ``extensions/<author login, lower-cased>/<name>/**`` and
``publishers/<author login>.json``. A pull request touching neither is "not a submission"
(owner review). One touching those paths **and** anything else, or another account's paths,
is refused.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from community.limits import PUBLISHER_RE

KIND_NONE = "not-a-submission"
KIND_SUBMISSION = "submission"
KIND_REFUSED = "refused"


@dataclass
class Classification:
    kind: str
    login: str
    problems: list[str] = field(default_factory=list)
    extension_names: set[str] = field(default_factory=set)
    touches_publisher_file: bool = False
    paths: list[str] = field(default_factory=list)


def changed_paths(files: list[dict[str, Any]]) -> list[str]:
    """Every path a change touches: the new name and, for a rename or copy, the old one."""
    paths: list[str] = []
    for f in files:
        paths.append(str(f.get("filename", "")))
        previous = f.get("previous_filename")
        if previous:
            paths.append(str(previous))
    return paths


def is_submission_path(path: str) -> bool:
    return path.startswith("extensions/") or path.startswith("publishers/")


def classify(files: list[dict[str, Any]], author_login: str) -> Classification:
    login = author_login.lower()
    paths = changed_paths(files)
    result = Classification(kind=KIND_NONE, login=login, paths=paths)
    if not any(is_submission_path(p) for p in paths):
        return result
    if not PUBLISHER_RE.match(login):
        result.kind = KIND_REFUSED
        result.problems.append(
            f"the login {author_login!r} cannot be a publisher name (lower-case letters, digits "
            "and single hyphens only)"
        )
        return result
    own_publisher = f"publishers/{login}.json"
    for f in files:
        status = f.get("status")
        for path in (f.get("filename"), f.get("previous_filename")):
            if not path:
                continue
            path = str(path)
            parts = path.split("/")
            if path == own_publisher:
                result.touches_publisher_file = True
                if status == "removed" or (
                    path == f.get("previous_filename") and path != f.get("filename")
                ):
                    result.problems.append(
                        f"{path}: a publisher file can only be changed by the owner"
                    )
                continue
            if len(parts) >= 4 and parts[0] == "extensions" and parts[1] == login and parts[2]:
                result.extension_names.add(parts[2])
                continue
            if parts[0] == "extensions" and len(parts) >= 2 and parts[1] == login:
                result.problems.append(f"{path}: files go inside extensions/{login}/<name>/")
            else:
                result.problems.append(
                    f"{path}: outside your own paths (extensions/{login}/ and {own_publisher})"
                )
    result.kind = KIND_REFUSED if result.problems else KIND_SUBMISSION
    return result
