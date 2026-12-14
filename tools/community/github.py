"""The small slice of the GitHub REST API the rules need, behind an interface.

``GitHub`` is what every rule takes; ``HttpGitHub`` is the real client (stdlib only, so the
auto-merge job installs nothing); tests pass an in-memory fake. ``HttpPyPI`` looks up the
digest PyPI publishes for a wheel.
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Protocol

_NEXT_LINK = re.compile(r'<([^>]+)>;\s*rel="next"')
MAX_PAGES = 10


class GitHub(Protocol):
    def get_user(self, login: str) -> dict[str, Any]: ...

    def get_pull(self, repo: str, number: int) -> dict[str, Any]: ...

    def list_pull_files(self, repo: str, number: int) -> list[dict[str, Any]]: ...

    def list_open_pulls(self, repo: str) -> list[dict[str, Any]]: ...

    def list_closed_pulls_since(self, repo: str, since: datetime) -> list[dict[str, Any]]: ...

    def list_check_runs(self, repo: str, sha: str) -> list[dict[str, Any]]: ...

    def list_workflow_runs(self, repo: str, sha: str) -> list[dict[str, Any]]: ...

    def merge_pull(self, repo: str, number: int, sha: str, title: str) -> dict[str, Any]: ...


def parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class HttpError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"GitHub API {status}: {message}")
        self.status = status


class HttpGitHub:
    def __init__(self, token: str | None = None, api_url: str | None = None):
        self.token = token if token is not None else os.environ.get("GITHUB_TOKEN", "")
        self.api_url = (
            api_url or os.environ.get("GITHUB_API_URL") or "https://api.github.com"
        ).rstrip("/")
        if not self.api_url.startswith("https://"):
            raise ValueError("the GitHub API URL must be https")

    def _request(self, method: str, url: str, body: dict | None = None) -> tuple[Any, dict]:
        if not url.startswith(self.api_url + "/"):
            raise ValueError(f"refusing to call {url}")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)  # noqa: S310 - https only
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", "turbo-ea-community-extensions")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310  # nosec B310
                raw = resp.read()
                headers = dict(resp.headers)
        except urllib.error.HTTPError as exc:
            raise HttpError(exc.code, exc.read().decode("utf-8", "replace")[:300]) from exc
        return (json.loads(raw) if raw else None), headers

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.api_url}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        return self._request("GET", url)[0]

    def _paged(self, path: str, params: dict[str, Any], key: str | None = None) -> list[Any]:
        url: str | None = f"{self.api_url}{path}?" + urllib.parse.urlencode(
            {**params, "per_page": 100}
        )
        items: list[Any] = []
        pages = 0
        while url and pages < MAX_PAGES:
            payload, headers = self._request("GET", url)
            items.extend(payload[key] if key else payload)
            match = _NEXT_LINK.search(headers.get("Link", "") or headers.get("link", ""))
            url = match.group(1) if match else None
            pages += 1
        return items

    def get_user(self, login: str) -> dict[str, Any]:
        return self._get(f"/users/{urllib.parse.quote(login)}")

    def get_pull(self, repo: str, number: int) -> dict[str, Any]:
        return self._get(f"/repos/{repo}/pulls/{int(number)}")

    def list_pull_files(self, repo: str, number: int) -> list[dict[str, Any]]:
        return self._paged(f"/repos/{repo}/pulls/{int(number)}/files", {})

    def list_open_pulls(self, repo: str) -> list[dict[str, Any]]:
        return self._paged(f"/repos/{repo}/pulls", {"state": "open", "sort": "created"})

    def list_closed_pulls_since(self, repo: str, since: datetime) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        url = f"/repos/{repo}/pulls"
        for page in range(1, MAX_PAGES + 1):
            batch = self._get(
                url,
                {
                    "state": "closed",
                    "sort": "updated",
                    "direction": "desc",
                    "per_page": 100,
                    "page": page,
                },
            )
            out.extend(batch)
            if len(batch) < 100 or parse_time(batch[-1]["updated_at"]) < since:
                break
        return out

    def list_check_runs(self, repo: str, sha: str) -> list[dict[str, Any]]:
        return self._paged(
            f"/repos/{repo}/commits/{sha}/check-runs", {"filter": "all"}, "check_runs"
        )

    def list_workflow_runs(self, repo: str, sha: str) -> list[dict[str, Any]]:
        return self._paged(f"/repos/{repo}/actions/runs", {"head_sha": sha}, "workflow_runs")

    def merge_pull(self, repo: str, number: int, sha: str, title: str) -> dict[str, Any]:
        url = f"{self.api_url}/repos/{repo}/pulls/{int(number)}/merge"
        body = {"merge_method": "squash", "sha": sha, "commit_title": title}
        return self._request("PUT", url, body)[0]


class HttpPyPI:
    """Published sha256 of a wheel file on PyPI (the JSON API)."""

    def __init__(self, base: str = "https://pypi.org"):
        if not base.startswith("https://"):
            raise ValueError("PyPI URL must be https")
        self.base = base.rstrip("/")

    def file_sha256(self, project: str, version: str, filename: str) -> str | None:
        url = f"{self.base}/pypi/{urllib.parse.quote(project)}/{urllib.parse.quote(version)}/json"
        req = urllib.request.Request(url, headers={"User-Agent": "turbo-ea-community-extensions"})  # noqa: S310 - https only
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310  # nosec B310
                payload = json.loads(resp.read())
        except (urllib.error.URLError, json.JSONDecodeError):
            return None
        for item in payload.get("urls") or []:
            if item.get("filename") == filename:
                return (item.get("digests") or {}).get("sha256")
        return None
