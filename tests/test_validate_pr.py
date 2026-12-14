import json
import shutil
from datetime import timedelta

import pytest
from conftest import (
    NOW,
    REPO,
    FakePyPI,
    diff_trees,
    keypair,
    make_code_extension,
    make_data_extension,
    pull_request,
    set_manifest,
    write_publisher,
)

from community.ownership import KIND_NONE, KIND_REFUSED, KIND_SUBMISSION
from community.validate_pr import render, validate_pr

ALICE = 101


@pytest.fixture
def repo(tmp_path, github):
    base = tmp_path / "base"
    base.mkdir()
    (base / "revoked.json").write_text('{"extensions": [], "publishers": []}\n')
    (base / "README.md").write_text("# Library\n")
    github.add_user("alice", ALICE)
    return base


def head_of(base):
    head = base.parent / "head"
    if head.exists():
        shutil.rmtree(head)
    shutil.copytree(base, head)
    return head


def run(github, base, head, login="alice", uid=ALICE, number=5, files=None):
    listed = diff_trees(base, head) if files is None else files
    github.files[number] = listed
    pr = pull_request(number, login, uid, files=len(listed))
    github.pulls[number] = pr
    event = {"pull_request": pr, "repository": {"full_name": REPO}}
    return validate_pr(event, base, head, github, FakePyPI(), NOW)


def new_data_submission(base, login="alice", uid=ALICE, name="cloud-principles"):
    head = head_of(base)
    write_publisher(head, login, uid)
    make_data_extension(head, login, name)
    return head


def test_first_data_submission_passes(repo, github):
    report = run(github, repo, new_data_submission(repo))
    assert report.kind == KIND_SUBMISSION and report.problems == []
    assert "passed" in render(report)


def test_documentation_change_is_not_a_submission(repo, github):
    head = head_of(repo)
    (head / "README.md").write_text("# Changed\n")
    report = run(github, repo, head)
    assert report.kind == KIND_NONE and report.ok


def test_touching_another_authors_folder_is_refused(repo, github):
    write_publisher(repo, "bob", 202)
    make_data_extension(repo, "bob")
    head = head_of(repo)
    set_manifest(head / "extensions/bob/cloud-principles", description="Hijacked.")
    report = run(github, repo, head)
    assert report.kind == KIND_REFUSED


def test_submission_that_also_edits_a_workflow_is_refused(repo, github):
    head = new_data_submission(repo)
    (head / ".github/workflows").mkdir(parents=True)
    (head / ".github/workflows/validate.yml").write_text("on: push\n")
    assert run(github, repo, head).kind == KIND_REFUSED


def test_missing_publisher_file_is_refused(repo, github):
    head = head_of(repo)
    make_data_extension(head, "alice")
    assert any("publishers/alice.json is missing" in p for p in run(github, repo, head).problems)


def test_publisher_file_with_someone_elses_id_is_refused(repo, github):
    head = head_of(repo)
    write_publisher(head, "alice", 999)
    make_data_extension(head, "alice")
    assert any("must be your account id" in p for p in run(github, repo, head).problems)


def test_changing_github_id_is_refused(repo, github):
    write_publisher(repo, "alice", ALICE)
    head = head_of(repo)
    write_publisher(head, "alice", 555)
    assert any("only be changed by the owner" in p for p in run(github, repo, head).problems)


def test_reregistered_login_cannot_update(repo, github):
    write_publisher(repo, "alice", ALICE)
    make_data_extension(repo, "alice")
    head = head_of(repo)
    ext = head / "extensions/alice/cloud-principles"
    set_manifest(ext, version="1.1.0")
    (ext / "CHANGELOG.md").write_text("## [1.1.0] - 2026-12-14\n- x\n")
    github.add_user("alice", 777)  # the login now belongs to a new account
    report = run(github, repo, head, uid=777)
    assert any("Only the original account can update" in p for p in report.problems)


def test_author_may_change_own_key(repo, github):
    write_publisher(repo, "alice", ALICE)
    head = head_of(repo)
    write_publisher(head, "alice", ALICE, keypair()[1])
    assert run(github, repo, head).problems == []


@pytest.mark.parametrize(("age", "ok"), [(29, False), (30, True)])
def test_account_age(repo, github, age, ok):
    github.add_user("alice", ALICE, age_days=age)
    report = run(github, repo, new_data_submission(repo))
    assert report.ok is ok


def test_bots_and_organisations_are_refused(repo, github):
    github.add_user("alice", ALICE, kind="Organization")
    assert not run(github, repo, new_data_submission(repo)).ok


def test_three_merged_in_seven_days_blocks_a_fourth(repo, github):
    github.merges["alice"] = [NOW - timedelta(days=1)] * 3
    assert any("7 days" in p for p in run(github, repo, new_data_submission(repo)).problems)


def test_merges_older_than_seven_days_or_by_others_do_not_count(repo, github):
    github.merges["alice"] = [NOW - timedelta(days=8), NOW - timedelta(days=9)]
    github.merges["alice"].append(NOW - timedelta(days=2))
    github.merges["carol"] = [NOW - timedelta(days=1)] * 5
    assert run(github, repo, new_data_submission(repo)).ok


def test_merge_count_is_asked_by_author_login(repo, github):
    """The count comes from a search by author (one request), not from paging through
    closed pull requests, so a flood of other closed pull requests cannot hide merges."""
    asked = []
    real = github.count_merged_by

    def spy(repo_name, login, since):
        asked.append((login, since))
        return real(repo_name, login, since)

    github.count_merged_by = spy
    run(github, repo, new_data_submission(repo))
    assert asked == [("alice", NOW - timedelta(days=7))]


def test_second_open_submission_is_refused(repo, github):
    github.pulls[4] = pull_request(4, "alice", ALICE)
    github.files[4] = [{"filename": "extensions/alice/other/extension.json", "status": "added"}]
    assert any(
        "one open submission" in p for p in run(github, repo, new_data_submission(repo)).problems
    )


def test_open_non_submission_pr_does_not_block(repo, github):
    github.pulls[4] = pull_request(4, "alice", ALICE)
    github.files[4] = [{"filename": "README.md", "status": "modified"}]
    assert run(github, repo, new_data_submission(repo)).ok


def test_listing_cap(repo, github):
    write_publisher(repo, "alice", ALICE)
    for i in range(10):
        make_data_extension(repo, "alice", f"pack-{i}")
        set_manifest(repo / f"extensions/alice/pack-{i}", name=f"Pack {i}")
    head = head_of(repo)
    make_data_extension(head, "alice", "pack-10")
    set_manifest(head / "extensions/alice/pack-10", name="Pack 10")
    assert any("at most 10 listings" in p for p in run(github, repo, head).problems)


def test_name_already_used_by_another_publisher(repo, github):
    write_publisher(repo, "bob", 202)
    make_data_extension(repo, "bob")
    set_manifest(repo / "extensions/bob/cloud-principles", name="CLOUD architecture principles")
    report = run(github, repo, new_data_submission(repo))
    assert any("already used by community-bob--cloud-principles" in p for p in report.problems)


def update(repo, version, changelog=True):
    write_publisher(repo, "alice", ALICE)
    make_data_extension(repo, "alice")
    head = head_of(repo)
    ext = head / "extensions/alice/cloud-principles"
    set_manifest(ext, version=version, description="Updated principles for cloud workloads.")
    if changelog:
        (ext / "CHANGELOG.md").write_text(f"# Changelog\n\n## [{version}] - 2026-12-14\n- x\n")
    return head


def test_update_with_higher_version_passes(repo, github):
    assert run(github, repo, update(repo, "1.0.1")).problems == []


@pytest.mark.parametrize("version", ["1.0.0", "0.9.9"])
def test_update_without_higher_version_is_refused(repo, github, version):
    assert any("immutable" in p for p in run(github, repo, update(repo, version)).problems)


def test_deleting_a_listing_is_refused(repo, github):
    write_publisher(repo, "alice", ALICE)
    make_data_extension(repo, "alice")
    head = head_of(repo)
    shutil.rmtree(head / "extensions/alice/cloud-principles")
    assert any("removing a listing" in p for p in run(github, repo, head).problems)


def test_too_many_files_and_incomplete_lists_are_refused(repo, github):
    head = new_data_submission(repo)
    many = [
        {"filename": f"extensions/alice/x/content/{i}.json", "status": "added"} for i in range(301)
    ]
    assert run(github, repo, head, files=many).kind == KIND_REFUSED
    listed = diff_trees(repo, head)
    github.files[5] = listed[:-1]
    pr = pull_request(5, "alice", ALICE, files=len(listed))
    github.pulls[5] = pr
    event = {"pull_request": pr, "repository": {"full_name": REPO}}
    assert validate_pr(event, repo, head, github, FakePyPI(), NOW).kind == KIND_REFUSED


def test_code_submission_passes_and_needs_a_key(repo, github):
    priv, pub = keypair()
    head = head_of(repo)
    write_publisher(head, "alice", ALICE, pub)
    make_code_extension(head, "alice", priv)
    assert run(github, repo, head).problems == []
    write_publisher(head, "alice", ALICE, None)
    assert any("public signing key" in p for p in run(github, repo, head).problems)


def test_bad_publisher_json_reports_problems(repo, github):
    head = head_of(repo)
    (head / "publishers").mkdir()
    (head / "publishers/alice.json").write_text(json.dumps({"github_id": ALICE}))
    assert not run(github, repo, head).ok


def test_revoked_publisher_cannot_submit(repo, github):
    (repo / "revoked.json").write_text(
        '{"extensions": [], "publishers": [{"publisher": "alice", "reason": "Spam.",'
        ' "revoked_at": "2026-12-01T10:00:00Z"}]}\n'
    )
    report = run(github, repo, new_data_submission(repo))
    assert "publisher alice is revoked" in report.problems


def test_invalid_revocation_list_fails_closed(repo, github):
    (repo / "revoked.json").write_text('{"extensions": []}\n')
    report = run(github, repo, new_data_submission(repo))
    assert any("revoked.json on main is invalid" in p for p in report.problems)


def test_first_key_passes_without_a_note(repo, github):
    write_publisher(repo, "alice", ALICE)
    head = head_of(repo)
    write_publisher(head, "alice", ALICE, keypair()[1])
    report = run(github, repo, head)
    assert report.problems == [] and not any("rotation" in n for n in report.notes)


def test_key_rotation_passes_the_rules_but_says_the_owner_reviews_it(repo, github):
    write_publisher(repo, "alice", ALICE, keypair()[1])
    head = head_of(repo)
    write_publisher(head, "alice", ALICE, keypair()[1])
    report = run(github, repo, head)
    assert report.problems == []
    assert any("Key rotation is reviewed by the owner" in n for n in report.notes)
    assert "Key rotation" in render(report)


def revoke(repo, entry):
    (repo / "revoked.json").write_text(
        json.dumps(
            {
                "extensions": [],
                "publishers": [{**entry, "reason": "Spam.", "revoked_at": "2026-12-01T10:00:00Z"}],
            }
        )
    )


def test_revoked_account_cannot_come_back_under_a_new_login(repo, github):
    write_publisher(repo, "mallory", 404)
    revoke(repo, {"publisher": "mallory"})
    github.add_user("mallory2", 404)
    head = new_data_submission(repo, login="mallory2", uid=404, name="again")
    report = run(github, repo, head, login="mallory2", uid=404)
    assert "this GitHub account belongs to a revoked publisher" in report.problems


def test_revocation_entry_may_carry_the_id_when_the_record_is_gone(repo, github):
    revoke(repo, {"publisher": "mallory", "github_id": 404})
    github.add_user("mallory2", 404)
    head = new_data_submission(repo, login="mallory2", uid=404, name="again")
    report = run(github, repo, head, login="mallory2", uid=404)
    assert "this GitHub account belongs to a revoked publisher" in report.problems


@pytest.mark.parametrize("bad", ['"404"', "0", "-1", "true"])
def test_revocation_github_id_must_be_a_positive_integer(repo, github, bad):
    (repo / "revoked.json").write_text(
        '{"extensions": [], "publishers": [{"publisher": "mallory", "reason": "Spam.",'
        f' "revoked_at": "2026-12-01T10:00:00Z", "github_id": {bad}}}]}}\n'
    )
    report = run(github, repo, new_data_submission(repo))
    assert any("revoked.json on main is invalid" in p for p in report.problems)
