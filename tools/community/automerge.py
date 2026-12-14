"""Merge submission pull requests that passed every required check.

Runs from the default branch's workflow definition with a write token. It never checks out,
reads or runs a pull request's files: everything is re-derived from the API, nothing is
taken from the event that woke it up. A pull request is merged only when

- it is open, not a draft, and targets ``main`` of this repository;
- every changed path (old and new names) is inside the author's own paths, so it touches no
  workflow, tool, document or other account's folder;
- the author's numeric id equals the ``github_id`` recorded on ``main`` (when recorded);
- every required check succeeded **on the exact head commit**, as a check run of the GitHub
  Actions app belonging to a ``pull_request`` workflow run of the expected workflow file in
  this repository;

and it is merged by squash with that head commit pinned, so a push after the checks ran
makes the merge fail instead of riding along.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from community.github import GitHub, HttpError
from community.limits import DEFAULT_BRANCH, MAX_PR_FILES, REQUIRED_CHECKS
from community.ownership import KIND_SUBMISSION, classify
from community.records import parse_publisher


@dataclass
class Verdict:
    number: int
    eligible: bool
    head_sha: str = ""
    reasons: list[str] = field(default_factory=list)
    title: str = ""


def checks_problems(api: GitHub, repo: str, sha: str) -> list[str]:
    runs = api.list_check_runs(repo, sha)
    workflow_runs = {
        w["check_suite_id"]: w
        for w in api.list_workflow_runs(repo, sha)
        if w.get("check_suite_id") is not None
    }
    problems = []
    for name, workflow_path in REQUIRED_CHECKS.items():
        candidates = [
            r
            for r in runs
            if r.get("name") == name and (r.get("app") or {}).get("slug") == "github-actions"
        ]
        if not candidates:
            problems.append(f"required check {name!r} has not run on {sha[:12]}")
            continue
        latest = max(candidates, key=lambda r: int(r.get("id", 0)))
        if latest.get("head_sha") != sha:
            problems.append(f"check {name!r} ran on another commit")
            continue
        if latest.get("status") != "completed" or latest.get("conclusion") != "success":
            problems.append(f"check {name!r} is {latest.get('status')}/{latest.get('conclusion')}")
            continue
        suite_id = (latest.get("check_suite") or {}).get("id")
        run = workflow_runs.get(suite_id)
        if run is None:
            problems.append(f"check {name!r} does not belong to a workflow run of this repository")
            continue
        if (
            run.get("path") != workflow_path
            or run.get("event") != "pull_request"
            or run.get("head_sha") != sha
            or (run.get("repository") or {}).get("full_name") != repo
        ):
            problems.append(f"check {name!r} was not produced by {workflow_path} for this commit")
    return problems


def evaluate(api: GitHub, repo: str, number: int, main_dir: Path) -> Verdict:
    pr = api.get_pull(repo, number)
    verdict = Verdict(number=number, eligible=False, head_sha=pr["head"]["sha"])
    reasons = verdict.reasons
    if pr.get("state") != "open" or pr.get("draft"):
        reasons.append("not an open, ready pull request")
        return verdict
    if pr["base"].get("ref") != DEFAULT_BRANCH or pr["base"]["repo"]["full_name"] != repo:
        reasons.append(f"does not target {DEFAULT_BRANCH} of {repo}")
        return verdict
    files = api.list_pull_files(repo, number)
    if len(files) > MAX_PR_FILES or len(files) != int(pr.get("changed_files", -1)):
        reasons.append("changed-file list is too long or incomplete")
        return verdict
    login = str(pr["user"]["login"])
    author_id = int(pr["user"]["id"])
    c = classify(files, login)
    if c.kind != KIND_SUBMISSION:
        reasons.append(
            "not a submission (it touches paths outside the author's own folder and publisher "
            "file); the owner reviews it"
        )
        reasons += c.problems
        return verdict
    recorded = main_dir / "publishers" / f"{c.login}.json"
    if recorded.is_file() and not recorded.is_symlink():
        publisher, problems = parse_publisher(recorded.read_bytes(), c.login)
        if publisher is None or publisher.github_id != author_id:
            reasons.append("author id does not match the recorded publisher")
            return verdict
    reasons += checks_problems(api, repo, verdict.head_sha)
    if reasons:
        return verdict
    again = api.get_pull(repo, number)
    if again["head"]["sha"] != verdict.head_sha:
        reasons.append("the head commit moved while checking")
        return verdict
    names = ", ".join(sorted(c.extension_names)) or "publisher record"
    verdict.title = f"Submission from {c.login}: {names} (#{number})"
    verdict.eligible = True
    return verdict


def sweep(api: GitHub, repo: str, main_dir: Path, *, dry_run: bool = False) -> list[Verdict]:
    verdicts = []
    for pr in api.list_open_pulls(repo):
        verdict = evaluate(api, repo, int(pr["number"]), main_dir)
        if verdict.eligible and not dry_run:
            try:
                api.merge_pull(repo, verdict.number, verdict.head_sha, verdict.title)
            except HttpError as exc:
                verdict.eligible = False
                verdict.reasons.append(f"merge refused: {exc}")
        verdicts.append(verdict)
    return verdicts


def describe(verdicts: list[Verdict]) -> list[str]:
    lines: list[str] = []
    for v in verdicts:
        state = "merged" if v.eligible else "left open"
        detail = "; ".join(v.reasons) if v.reasons else v.title
        lines.append(f"#{v.number} {state}: {detail}")
    return lines
