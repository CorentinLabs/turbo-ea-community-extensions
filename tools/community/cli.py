"""Command line: ``python -P -m community.cli <command>`` with ``PYTHONPATH=<tools dir>``."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from community import automerge, publish, sarif, validate_pr
from community.github import HttpGitHub, HttpPyPI

TOOLS_DIR = Path(__file__).resolve().parent.parent


def _summary(text: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text)
    print(text)


def _escape(message: str) -> str:
    return message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def cmd_validate_pr(args: argparse.Namespace) -> int:
    event = json.loads(Path(args.event).read_text(encoding="utf-8"))
    report = validate_pr.validate_pr(
        event,
        Path(args.trusted),
        Path(args.pr),
        HttpGitHub(),
        HttpPyPI(),
        datetime.now(UTC),
    )
    for problem in report.problems:
        print(f"::error::{_escape(problem)}")
    _summary(validate_pr.render(report))
    return 0 if report.ok else 1


def cmd_automerge(args: argparse.Namespace) -> int:
    repo = os.environ["GITHUB_REPOSITORY"]
    verdicts = automerge.sweep(HttpGitHub(), repo, Path(args.main), dry_run=args.dry_run)
    lines = automerge.describe(verdicts) or ["no open pull requests"]
    _summary("## Auto-merge\n\n" + "\n".join(f"- {line}" for line in lines) + "\n")
    return 0


def cmd_publish(args: argparse.Namespace) -> int:
    signing_key = os.environ.pop("COMMUNITY_SIGNING_KEY", "").strip() or None
    public_key = publish.read_public_key_file(TOOLS_DIR / "community-public-key.txt")
    result = publish.publish(
        Path(args.repo),
        Path(args.dist),
        datetime.now(UTC),
        signing_key=signing_key,
        public_key=public_key,
        package_index=HttpPyPI(),
    )
    del signing_key
    for notice in result.notices:
        print(f"::notice::{_escape(notice)}")
    for skipped in result.skipped:
        print(f"::warning::skipped: {_escape(skipped)}")
    for error in result.errors:
        print(f"::error::{_escape(error)}")
    if result.errors:
        _summary(
            "## Publish\n\nFailed; nothing was written or pushed.\n\n"
            + "".join(f"- {e}\n" for e in result.errors)
        )
    else:
        count = len(result.index.get("extensions") or [])
        lines = [
            f"## Publish\n\n{count} listing(s) in the index; index "
            f"{'changed' if result.changed else 'unchanged'}.\n"
        ]
        if result.skipped:
            lines.append("\n### Skipped (the others were published)\n\n")
            lines += [f"- {s}\n" for s in result.skipped]
        _summary("".join(lines))
    if args.changed_flag:
        # Read by the push step of publish.yml: no push unless this run changed dist.
        changed = result.changed and not result.errors
        Path(args.changed_flag).write_text("true" if changed else "false")
    return 1 if result.errors else 0


def cmd_sarif_gate(args: argparse.Namespace) -> int:
    failures = sarif.gate([Path(p) for p in args.paths])
    for f in failures:
        print(f"::error::{_escape(f)}")
    print(f"{len(failures)} result(s) at or above the gate")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="community")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("validate-pr")
    p.add_argument("--trusted", required=True, help="checkout of the base revision")
    p.add_argument("--pr", required=True, help="checkout of the pull request head (data only)")
    p.add_argument("--event", required=True)
    p = sub.add_parser("automerge")
    p.add_argument("--main", required=True, help="checkout of main")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("publish")
    p.add_argument("--repo", required=True, help="checkout of main with full history")
    p.add_argument("--dist", required=True, help="worktree of the dist branch")
    p.add_argument("--changed-flag", help="write true/false here")
    p = sub.add_parser("sarif-gate")
    p.add_argument("paths", nargs="+")
    args = parser.parse_args(argv)
    handlers = {
        "validate-pr": cmd_validate_pr,
        "automerge": cmd_automerge,
        "publish": cmd_publish,
        "sarif-gate": cmd_sarif_gate,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
