from community.ownership import KIND_NONE, KIND_REFUSED, KIND_SUBMISSION, classify


def f(name, status="added", previous=None):
    d = {"filename": name, "status": status}
    if previous:
        d["previous_filename"] = previous
    return d


def test_own_paths_are_a_submission():
    c = classify([f("extensions/alice/x/extension.json"), f("publishers/alice.json")], "Alice")
    assert c.kind == KIND_SUBMISSION and c.extension_names == {"x"} and c.touches_publisher_file


def test_documentation_only_is_not_a_submission():
    assert classify([f("README.md", "modified")], "alice").kind == KIND_NONE


def test_another_authors_folder_is_refused():
    c = classify([f("extensions/alice/x/a.json"), f("extensions/bob/y/a.json")], "alice")
    assert c.kind == KIND_REFUSED and any("extensions/bob" in p for p in c.problems)


def test_login_prefix_confusion_is_refused():
    # "a" must not own "a-b"'s folder, and "a-b" must not own "a"'s.
    assert classify([f("extensions/a-b/x/extension.json")], "a").kind == KIND_REFUSED
    assert classify([f("extensions/a/x/extension.json")], "a-b").kind == KIND_REFUSED
    assert classify([f("publishers/a-b.json")], "a").kind == KIND_REFUSED


def test_submission_touching_a_workflow_or_tool_is_refused():
    for other in (".github/workflows/publish.yml", "tools/community/automerge.py", "revoked.json"):
        c = classify([f("extensions/alice/x/extension.json"), f(other, "modified")], "alice")
        assert c.kind == KIND_REFUSED, other


def test_rename_out_of_someone_elses_folder_is_refused():
    c = classify(
        [f("extensions/alice/x/a.json", "renamed", previous="extensions/bob/x/a.json")], "alice"
    )
    assert c.kind == KIND_REFUSED


def test_deleting_or_renaming_own_publisher_file_is_refused():
    assert classify([f("publishers/alice.json", "removed")], "alice").kind == KIND_REFUSED
    c = classify(
        [f("publishers/alice2.json", "renamed", previous="publishers/alice.json")], "alice"
    )
    assert c.kind == KIND_REFUSED


def test_files_directly_under_the_login_folder_are_refused():
    assert classify([f("extensions/alice/notes.md")], "alice").kind == KIND_REFUSED


def test_login_that_cannot_be_a_publisher_is_refused():
    c = classify([f("extensions/dependabot[bot]/x/a.json")], "dependabot[bot]")
    assert c.kind == KIND_REFUSED
    assert classify([f("extensions/a--b/x/a.json")], "a--b").kind == KIND_REFUSED


def test_paths_with_control_characters_are_never_a_submission():
    for bad in (
        "extensions/alice/foo\n/extension.json",
        "extensions/alice/foo/extension.json\n",
        "extensions/alice/foo/‮evil.json",
        "publishers/alice.json\x00",
    ):
        c = classify([f(bad)], "alice")
        assert c.kind == KIND_REFUSED, repr(bad)
        c = classify([f("extensions/alice/ok/extension.json"), f(bad)], "alice")
        assert c.kind == KIND_REFUSED, repr(bad)


def test_folder_name_outside_the_name_rules_is_refused():
    assert classify([f("extensions/alice/X/extension.json")], "alice").kind == KIND_REFUSED
