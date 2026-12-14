import json
from datetime import timedelta

import pytest
from conftest import NOW, REPO, keypair, pull_request, write_publisher

from community.automerge import checks_problems, evaluate, merge_title, sweep
from community.limits import REQUIRED_CHECKS

SHA = "a" * 40
ALICE = 101
FORK = "alice/turbo-ea-community-extensions"
FRESH = (NOW - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")


def green(
    github,
    sha=SHA,
    *,
    skip=None,
    override=None,
    head_repo=FORK,
    branch="submit",
    started=FRESH,
    id_base=0,
    suite_base=1000,
    append=False,
):
    """Every required check succeeded, in workflow runs for ``head_repo``/``branch``."""
    suites: dict[str, int] = {}
    runs = github.workflow_runs.get(sha, []) if append else []
    for i, (name, path) in enumerate(REQUIRED_CHECKS.items(), start=1):
        if path not in suites:
            suites[path] = suite_base + len(suites)
            runs.append(
                {
                    "id": suites[path],
                    "check_suite_id": suites[path],
                    "path": path,
                    "event": "pull_request",
                    "head_sha": sha,
                    "head_branch": branch,
                    "head_repository": {"full_name": head_repo},
                    "repository": {"full_name": REPO},
                    "run_started_at": started,
                }
            )
            github.suite_check_runs[suites[path]] = []
        if name == skip:
            continue
        run = {
            "id": id_base + i,
            "name": name,
            "head_sha": sha,
            "status": "completed",
            "conclusion": "success",
            "app": {"slug": "github-actions"},
        }
        if override and name in override:
            run.update(override[name])
        github.suite_check_runs[suites[path]].append(run)
    github.workflow_runs[sha] = runs


def submission(github, files=None, number=7, login="alice", uid=ALICE, sha=SHA, **kw):
    files = files or [
        {"filename": f"extensions/{login}/x/extension.json", "status": "added"},
        {"filename": f"publishers/{login}.json", "status": "added"},
    ]
    kw.setdefault("head_repo", f"{login}/turbo-ea-community-extensions")
    github.pulls[number] = pull_request(number, login, uid, sha, files=len(files), **kw)
    github.files[number] = files
    manifest = {"key": f"community-{login}--x", "version": "1.0.0"}
    github.contents[(f"extensions/{login}/x/extension.json", sha)] = json.dumps(manifest).encode()
    github.contents[(f"publishers/{login}.json", sha)] = json.dumps(
        {"github_id": uid, "login": login, "key": None}
    ).encode()
    return number


def judge(github, main, number=7):
    return evaluate(github, REPO, number, main, now=NOW, stale_since=None)


@pytest.fixture
def main(tmp_path):
    return tmp_path


def test_green_submission_is_merged_with_the_head_pinned(github, main):
    submission(github)
    green(github)
    verdicts = sweep(github, REPO, main, now=NOW)
    assert verdicts[0].eligible
    assert github.merged == [(7, SHA, "Submission from alice: community-alice--x 1.0.0 (#7)", "")]


def test_dry_run_merges_nothing(github, main):
    submission(github)
    green(github)
    assert sweep(github, REPO, main, now=NOW, dry_run=True)[0].eligible and github.merged == []


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/validate.yml",
        "tools/community/automerge.py",
        "extensions/bob/y/a.json",
        "revoked.json",
        "publishers/bob.json",
        "extensions/alice/x\n/a.json",
        "extensions/alice/x/a‮.json",
        "extensions/alice/X/a.json",
    ],
)
def test_pr_touching_anything_else_is_never_merged_whatever_its_checks(github, main, path):
    submission(
        github,
        files=[
            {"filename": "extensions/alice/x/a.json", "status": "added"},
            {"filename": path, "status": "modified"},
        ],
    )
    green(github)
    assert not judge(github, main).eligible
    sweep(github, REPO, main, now=NOW)
    assert github.merged == []


def test_non_submission_is_never_merged(github, main):
    submission(github, files=[{"filename": "README.md", "status": "modified"}])
    green(github)
    assert not judge(github, main).eligible


def test_missing_or_failed_check_blocks(github, main):
    submission(github)
    green(github, skip="Submission scanners")
    assert not judge(github, main).eligible
    green(github, override={"Secret scan": {"conclusion": "failure"}})
    assert not judge(github, main).eligible
    green(github, override={"Tests and lint": {"status": "in_progress", "conclusion": None}})
    assert not judge(github, main).eligible


def test_check_from_another_app_or_workflow_does_not_count(github, main):
    submission(github)
    green(github, override={"Submission rules": {"app": {"slug": "some-other-app"}}})
    assert not judge(github, main).eligible
    green(github)
    for w in github.workflow_runs[SHA]:
        if w["path"].endswith("validate.yml"):
            w["path"] = ".github/workflows/evil.yml"
    assert not judge(github, main).eligible


def test_check_from_a_non_pull_request_event_does_not_count(github, main):
    submission(github)
    green(github)
    github.workflow_runs[SHA][0]["event"] = "workflow_dispatch"
    assert not judge(github, main).eligible


def test_latest_run_of_a_check_decides(github, main):
    submission(github)
    green(github)
    suite = github.workflow_runs[SHA][0]["check_suite_id"]
    first = github.suite_check_runs[suite][0]
    github.suite_check_runs[suite].append(dict(first, id=99, conclusion="failure"))
    assert not judge(github, main).eligible


def test_head_moving_during_evaluation_blocks(github, main):
    submission(github)
    green(github)
    github.move_head_on_second_read = True
    assert not judge(github, main).eligible


def test_author_id_must_match_recorded_publisher(github, main):
    write_publisher(main, "alice", 999)
    submission(github)
    green(github)
    assert not judge(github, main).eligible
    write_publisher(main, "alice", ALICE)
    assert judge(github, main).eligible


def test_draft_wrong_base_or_fork_base_is_not_merged(github, main):
    submission(github)
    green(github)
    github.pulls[7]["draft"] = True
    assert not judge(github, main).eligible
    github.pulls[7]["draft"] = False
    github.pulls[7]["base"]["ref"] = "dist"
    assert not judge(github, main).eligible


def test_incomplete_file_list_blocks(github, main):
    submission(github)
    github.pulls[7]["changed_files"] = 3
    green(github)
    assert not judge(github, main).eligible


# --- required checks: success only, present, fresh ------------------------------------------

NOT_SUCCESS = [
    "skipped",
    "neutral",
    "failure",
    "cancelled",
    "timed_out",
    "action_required",
    "stale",
    None,
    "SUCCESS",
    "",
]


def problems_for(github, sha=SHA):
    submission(github, sha=sha)
    return checks_problems(github, REPO, github.pulls[7], NOW, None)


def test_all_green_has_no_check_problems(github):
    green(github)
    assert problems_for(github) == []


@pytest.mark.parametrize("name", list(REQUIRED_CHECKS))
@pytest.mark.parametrize("conclusion", NOT_SUCCESS)
def test_any_conclusion_but_success_is_not_eligible(github, name, conclusion):
    green(github, override={name: {"conclusion": conclusion}})
    problems = problems_for(github)
    assert len(problems) == 1 and repr(name) in problems[0]


@pytest.mark.parametrize("name", list(REQUIRED_CHECKS))
def test_an_absent_required_check_is_not_eligible(github, name):
    green(github, skip=name)
    problems = problems_for(github)
    assert problems == [f"required check {name!r} has not run for this pull request on {SHA[:12]}"]


def test_failed_rules_with_skipped_scanners_is_not_merged(github, main):
    """The real shape when "Submission rules" fails: "Submission scanners" is skipped."""
    submission(github)
    green(
        github,
        override={
            "Submission rules": {"conclusion": "failure"},
            "Submission scanners": {"conclusion": "skipped"},
        },
    )
    verdict = judge(github, main)
    assert not verdict.eligible
    assert any("Submission scanners" in r for r in verdict.reasons)
    assert github.merged == []


def test_results_older_than_24_hours_are_stale(github):
    green(github, started=(NOW - timedelta(hours=25)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    problems = problems_for(github)
    assert len(problems) == len(REQUIRED_CHECKS)
    assert all("older than 24 hours" in p and "close and reopen" in p for p in problems)


def test_results_older_than_a_rule_change_on_main_are_stale(github, main):
    submission(github)
    green(github)
    github.main_changes["tools"] = NOW - timedelta(minutes=30)  # after the runs started
    verdicts = sweep(github, REPO, main, now=NOW, dry_run=True)
    assert not verdicts[0].eligible
    assert any("rules on main last changed" in r for r in verdicts[0].reasons)
    github.main_changes["tools"] = NOW - timedelta(hours=2)  # before
    assert sweep(github, REPO, main, now=NOW, dry_run=True)[0].eligible


@pytest.mark.parametrize("path", [".github", ".semgrep", "revoked.json"])
def test_every_rule_path_makes_results_stale(github, main, path):
    submission(github)
    green(github)
    github.main_changes[path] = NOW - timedelta(minutes=5)
    assert not sweep(github, REPO, main, now=NOW, dry_run=True)[0].eligible


# --- check-run poisoning: only this pull request's own head repository and branch count ---


def test_another_pull_request_on_the_same_commit_cannot_block(github):
    green(github)  # alice's own runs: green
    green(  # mallory's pull request from her fork, same commit, newer failing runs
        github,
        head_repo="mallory/turbo-ea-community-extensions",
        override={n: {"conclusion": "failure"} for n in REQUIRED_CHECKS},
        id_base=1000,
        suite_base=5000,
        append=True,
    )
    assert problems_for(github) == []


def test_another_pull_request_on_the_same_commit_cannot_unblock(github):
    green(github, override={"Submission rules": {"conclusion": "failure"}})
    green(
        github,
        head_repo="mallory/turbo-ea-community-extensions",
        id_base=1000,
        suite_base=5000,
        append=True,
    )
    assert len(problems_for(github)) == 1


def test_same_fork_other_branch_does_not_count(github):
    green(github, branch="other")
    assert len(problems_for(github)) == len(REQUIRED_CHECKS)


# --- key continuity --------------------------------------------------------------------------


def test_replacing_a_recorded_key_is_never_merged(github, main):
    write_publisher(main, "alice", ALICE, keypair()[1])
    submission(github)
    github.contents[("publishers/alice.json", SHA)] = json.dumps(
        {"github_id": ALICE, "login": "alice", "key": keypair()[1]}
    ).encode()
    green(github)
    verdict = judge(github, main)
    assert not verdict.eligible
    assert any("key rotation is reviewed by the owner" in r for r in verdict.reasons)


def test_removing_a_recorded_key_is_never_merged(github, main):
    write_publisher(main, "alice", ALICE, keypair()[1])
    submission(github)
    green(github)  # the head record carries "key": null
    assert not judge(github, main).eligible


def test_setting_a_first_key_stays_automatic(github, main):
    write_publisher(main, "alice", ALICE, None)
    submission(github)
    github.contents[("publishers/alice.json", SHA)] = json.dumps(
        {"github_id": ALICE, "login": "alice", "key": keypair()[1]}
    ).encode()
    green(github)
    assert judge(github, main).eligible


# --- robustness ------------------------------------------------------------------------------


def test_one_failing_pull_request_does_not_stop_the_sweep(github, main):
    submission(github, number=7)
    submission(github, number=8, login="bob", uid=202, sha="b" * 40)
    green(github, sha="b" * 40, head_repo="bob/turbo-ea-community-extensions")
    github.fail_pulls.add(7)
    verdicts = {v.number: v for v in sweep(github, REPO, main, now=NOW)}
    assert not verdicts[7].eligible and "evaluation failed" in verdicts[7].reasons[0]
    assert verdicts[8].eligible and [m[0] for m in github.merged] == [8]


def test_workflow_run_hint_evaluates_only_that_head(github, main):
    submission(github, number=7)
    submission(github, number=8, login="bob", uid=202, sha="b" * 40)
    green(github)
    green(github, sha="b" * 40, head_repo="bob/turbo-ea-community-extensions")
    verdicts = sweep(github, REPO, main, now=NOW, head_sha=SHA, dry_run=True)
    assert [v.number for v in verdicts] == [7]


def test_merge_title_uses_only_validated_values(github):
    submission(github)
    title, problem = merge_title(github, REPO, SHA, "alice", {"x"}, 7)
    assert title == "Submission from alice: community-alice--x 1.0.0 (#7)" and problem is None
    github.contents[("extensions/alice/x/extension.json", SHA)] = json.dumps(
        {"key": "community-alice--x", "version": "1.0.0\n[click](https://evil)"}
    ).encode()
    title, problem = merge_title(github, REPO, SHA, "alice", {"x"}, 7)
    assert title is None and "not valid" in problem


def test_publisher_only_title(github):
    title, _ = merge_title(github, REPO, SHA, "alice", set(), 7)
    assert title == "Publisher record for alice (#7)"
