import pytest
from conftest import REPO, pull_request, write_publisher

from community.automerge import evaluate, sweep
from community.limits import REQUIRED_CHECKS

SHA = "a" * 40
ALICE = 101


def green(github, sha=SHA, *, skip=None, override=None):
    runs, workflows = [], {}
    for i, (name, path) in enumerate(REQUIRED_CHECKS.items(), start=1):
        if name == skip:
            continue
        suite = workflows.setdefault(path, 1000 + len(workflows))
        run = {
            "id": i,
            "name": name,
            "head_sha": sha,
            "status": "completed",
            "conclusion": "success",
            "app": {"slug": "github-actions"},
            "check_suite": {"id": suite},
        }
        if override and name in override:
            run.update(override[name])
        runs.append(run)
    github.check_runs[sha] = runs
    github.workflow_runs[sha] = [
        {
            "check_suite_id": suite,
            "path": path,
            "event": "pull_request",
            "head_sha": sha,
            "repository": {"full_name": REPO},
        }
        for path, suite in workflows.items()
    ]


def submission(github, files=None, number=7, login="alice", uid=ALICE):
    files = files or [
        {"filename": "extensions/alice/x/extension.json", "status": "added"},
        {"filename": "publishers/alice.json", "status": "added"},
    ]
    github.pulls[number] = pull_request(number, login, uid, SHA, files=len(files))
    github.files[number] = files
    return number


@pytest.fixture
def main(tmp_path):
    return tmp_path


def test_green_submission_is_merged_with_the_head_pinned(github, main):
    submission(github)
    green(github)
    verdicts = sweep(github, REPO, main)
    assert verdicts[0].eligible
    assert github.merged == [(7, SHA, "Submission from alice: x (#7)")]


def test_dry_run_merges_nothing(github, main):
    submission(github)
    green(github)
    assert sweep(github, REPO, main, dry_run=True)[0].eligible and github.merged == []


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/validate.yml",
        "tools/community/automerge.py",
        "extensions/bob/y/a.json",
        "revoked.json",
        "publishers/bob.json",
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
    assert not evaluate(github, REPO, 7, main).eligible
    sweep(github, REPO, main)
    assert github.merged == []


def test_non_submission_is_never_merged(github, main):
    submission(github, files=[{"filename": "README.md", "status": "modified"}])
    green(github)
    assert not evaluate(github, REPO, 7, main).eligible


def test_missing_or_failed_check_blocks(github, main):
    submission(github)
    green(github, skip="Submission scanners")
    assert not evaluate(github, REPO, 7, main).eligible
    green(github, override={"Secret scan": {"conclusion": "failure"}})
    assert not evaluate(github, REPO, 7, main).eligible
    green(github, override={"CodeQL (python)": {"conclusion": "skipped"}})
    assert not evaluate(github, REPO, 7, main).eligible
    green(github, override={"Tests and lint": {"status": "in_progress", "conclusion": None}})
    assert not evaluate(github, REPO, 7, main).eligible


def test_check_from_another_app_or_workflow_does_not_count(github, main):
    submission(github)
    green(github, override={"Submission rules": {"app": {"slug": "some-other-app"}}})
    assert not evaluate(github, REPO, 7, main).eligible
    green(github)
    for w in github.workflow_runs[SHA]:
        if w["path"].endswith("validate.yml"):
            w["path"] = ".github/workflows/evil.yml"
    assert not evaluate(github, REPO, 7, main).eligible


def test_check_from_a_non_pull_request_event_does_not_count(github, main):
    submission(github)
    green(github)
    github.workflow_runs[SHA][0]["event"] = "workflow_dispatch"
    assert not evaluate(github, REPO, 7, main).eligible


def test_latest_run_of_a_check_decides(github, main):
    submission(github)
    green(github)
    rerun = dict(github.check_runs[SHA][0], id=99, conclusion="failure")
    github.check_runs[SHA].append(rerun)
    assert not evaluate(github, REPO, 7, main).eligible


def test_head_moving_during_evaluation_blocks(github, main):
    submission(github)
    green(github)
    github.move_head_on_second_read = True
    assert not evaluate(github, REPO, 7, main).eligible


def test_author_id_must_match_recorded_publisher(github, main):
    write_publisher(main, "alice", 999)
    submission(github)
    green(github)
    assert not evaluate(github, REPO, 7, main).eligible
    write_publisher(main, "alice", ALICE)
    assert evaluate(github, REPO, 7, main).eligible


def test_draft_wrong_base_or_fork_base_is_not_merged(github, main):
    submission(github)
    green(github)
    github.pulls[7]["draft"] = True
    assert not evaluate(github, REPO, 7, main).eligible
    github.pulls[7]["draft"] = False
    github.pulls[7]["base"]["ref"] = "dist"
    assert not evaluate(github, REPO, 7, main).eligible


def test_incomplete_file_list_blocks(github, main):
    submission(github)
    github.pulls[7]["changed_files"] = 3
    green(github)
    assert not evaluate(github, REPO, 7, main).eligible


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


def test_all_green_has_no_check_problems(github):
    from community.automerge import checks_problems

    green(github)
    assert checks_problems(github, REPO, SHA) == []


@pytest.mark.parametrize("name", list(REQUIRED_CHECKS))
@pytest.mark.parametrize("conclusion", NOT_SUCCESS)
def test_any_conclusion_but_success_is_not_eligible(github, name, conclusion):
    from community.automerge import checks_problems

    green(github, override={name: {"conclusion": conclusion}})
    problems = checks_problems(github, REPO, SHA)
    assert len(problems) == 1 and repr(name) in problems[0]


@pytest.mark.parametrize("name", list(REQUIRED_CHECKS))
def test_an_absent_required_check_is_not_eligible(github, name):
    from community.automerge import checks_problems

    green(github, skip=name)
    problems = checks_problems(github, REPO, SHA)
    assert problems == [f"required check {name!r} has not run on {SHA[:12]}"]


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
    verdict = evaluate(github, REPO, 7, main)
    assert not verdict.eligible
    assert any("Submission scanners" in r for r in verdict.reasons)
    assert github.merged == []
