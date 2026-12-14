import json
import os

import pytest
from conftest import make_data_extension, set_manifest

from community import teaxlib
from community.extension import parse_key, validate_extension


def check(ext_dir, login="alice"):
    return validate_extension(ext_dir, login, None)[1]


def test_vendored_teax_has_the_shared_data_only_rules():
    assert teaxlib.has_community_rules()


def test_good_data_extension_passes(tmp_path):
    assert check(make_data_extension(tmp_path, "alice")) == []


def test_key_shapes():
    assert parse_key("community-alice--x") == ("data", "alice", "x")
    assert parse_key("local-a-b--hello-world") == ("code", "a-b", "hello-world")
    assert parse_key("community-alice-x") is None
    assert parse_key("community-alice----x") is None
    assert parse_key("vendor-thing") is None


def test_key_must_match_folder_and_login(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    set_manifest(ext, key="community-bob--cloud-principles")
    assert any("names publisher 'bob'" in p for p in check(ext))
    set_manifest(ext, key="community-alice--other")
    assert any("folder name" in p for p in check(ext))


def test_license_required_and_non_empty(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    (ext / "LICENSE").write_text("  \n")
    assert any("LICENSE" in p for p in check(ext))
    (ext / "LICENSE").unlink()
    assert any("LICENSE" in p for p in check(ext))


def test_changelog_entry_for_the_version_required(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    set_manifest(ext, version="1.1.0")
    assert any("no '## [1.1.0]' entry" in p for p in check(ext))


def test_no_code_in_a_data_extension(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    for rel in ("backend/x.py", "frontend/a.js", "dist/x.teax"):
        (ext / rel).parent.mkdir(exist_ok=True)
        (ext / rel).write_text("x = 1\n")
    problems = check(ext)
    assert sum("carries no code" in p for p in problems) == 3


def test_refused_sheets(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    (ext / "content" / "calc.json").write_text(json.dumps({"Calculations": [], "Surveys": []}))
    set_manifest(ext, content=["content/principles.json", "content/calc.json"])
    problems = check(ext)
    assert any("'Calculations'" in p for p in problems) and any("'Surveys'" in p for p in problems)


def test_core_data_only_rules_are_applied(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    set_manifest(ext, capabilities=["content", "backend"], grants=["core.cards.write"])
    problems = check(ext)
    assert any("not allowed in a community pack" in p for p in problems)


def test_missing_community_problems_fails_closed(tmp_path, monkeypatch):
    ext = make_data_extension(tmp_path, "alice")
    real = teaxlib.teax()

    class OlderTeax:  # a vendored teax.py from before core added the data-only rules
        def __getattr__(self, name):
            if name == "community_problems":
                raise AttributeError(name)
            return getattr(real, name)

    monkeypatch.setattr(teaxlib, "teax", lambda: OlderTeax())
    assert any("has no community_problems" in p for p in check(ext))


def test_listing_text_rules(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    set_manifest(ext, name="Cloud‮ principles", description="Buy now at spam.xyz")
    problems = check(ext)
    assert any("RIGHT-TO-LEFT OVERRIDE" in p for p in problems)
    assert any("domain" in p for p in problems)


def test_content_url_must_be_https(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    payload = json.loads((ext / "content/principles.json").read_text())
    payload["Principles"][0]["description"] = "See http://example.org"
    (ext / "content/principles.json").write_text(json.dumps(payload))
    assert any("only https://" in p for p in check(ext))


def test_row_cap(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    rows = [{"title": f"P{i}", "description": "d", "is_active": True} for i in range(5001)]
    (ext / "content/principles.json").write_text(json.dumps({"Principles": rows}))
    assert any("content rows" in p for p in check(ext))


def test_size_cap(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    rows = [{"title": f"P{i}", "description": "d" * 1200} for i in range(4500)]
    (ext / "content/principles.json").write_text(json.dumps({"Principles": rows}))
    assert any("at most 5 MiB" in p for p in check(ext))


def test_duplicate_keys_in_content_refused(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    (ext / "content/principles.json").write_text('{"Principles": [], "Principles": []}')
    assert any("duplicate key" in p for p in check(ext))


def test_symlink_in_tree_is_refused_and_not_followed(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    secret = tmp_path / "secret.txt"
    secret.write_text("top secret")
    os.symlink(secret, ext / "content" / "leak.json")
    problems = check(ext)
    assert any("symbolic links" in p for p in problems)
    assert not any("top secret" in p for p in problems)


def test_hidden_files_and_empty_folders_and_executables_are_refused(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    (ext / ".gitleaks.toml").write_text("[allowlist]\n")
    (ext / "sub").mkdir()
    (ext / "README.md").chmod(0o755)
    problems = check(ext)
    assert any("hidden files" in p for p in problems)
    assert any("is empty" in p for p in problems)
    assert any("executable" in p for p in problems)


@pytest.mark.parametrize("version", ["1.0", "01.0.0", "1.0.0-beta", "v1.0.0"])
def test_version_shape(tmp_path, version):
    ext = make_data_extension(tmp_path, "alice")
    set_manifest(ext, version=version)
    assert any("MAJOR.MINOR.PATCH" in p for p in check(ext))


@pytest.mark.parametrize("core", [{"min": "2.244"}, {"min": "v2.244.0"}, {}, "2.244.0"])
def test_core_min_must_be_a_strict_version(tmp_path, core):
    # Turbo EA drops an index entry whose core_min is not one.
    ext = make_data_extension(tmp_path, "alice")
    set_manifest(ext, core=core)
    assert "core.min must be a version like 2.244.0" in check(ext)


def test_summary_from_description_is_trimmed():
    from community.text import listing_summary

    assert listing_summary({"description": "Hello   \nmore"}) == "Hello"
    long = listing_summary({"description": "word " * 100})
    assert len(long) <= 160 and long == long.strip() and long.endswith("…")


WRONG_TYPES = ["x", 7, None, [], {}, ["a"], {"a": 1}, True]


def test_malformed_manifest_fields_fail_and_never_crash(tmp_path):
    base = make_data_extension(tmp_path, "alice")
    fields = list(json.loads((base / "extension.json").read_text())) + ["summary", "backend"]
    for field in fields:
        for value in WRONG_TYPES:
            set_manifest(base, **{field: value})
            check(base)  # must return problems, not raise
        base = make_data_extension(tmp_path / f"f-{field}", "alice")
    (base / "extension.json").write_text("[1, 2]")
    assert check(base)


def test_size_message_follows_the_constant(tmp_path, monkeypatch):
    from community import extension

    ext = make_data_extension(tmp_path, "alice")
    monkeypatch.setattr(extension, "MAX_DATA_SOURCE_BYTES", 2048)
    assert any("a data extension is at most 2 KiB" in p for p in check(ext))


@pytest.mark.parametrize(
    "n, text", [(5 * 1024 * 1024, "5 MiB"), (512 * 1024, "512 KiB"), (1500, "1500 bytes")]
)
def test_human_bytes(n, text):
    from community.limits import human_bytes

    assert human_bytes(n) == text


# --- anchors: a value with a trailing newline or control character never validates ----------


@pytest.mark.parametrize("suffix", ["\n", "\r", "\x00", "‮"])
def test_key_regexes_refuse_a_trailing_control_character(suffix):
    from community.limits import EXT_NAME_RE, KEY_RE, PUBLISHER_RE, VERSION_RE

    assert parse_key("community-alice--foo" + suffix) is None
    assert not KEY_RE.fullmatch("community-alice--foo" + suffix)
    assert not VERSION_RE.fullmatch("1.0.0" + suffix)
    assert not EXT_NAME_RE.fullmatch("foo" + suffix)
    assert not PUBLISHER_RE.fullmatch("alice" + suffix)
    # .match (not fullmatch) must also refuse: every pattern ends in \Z, not $.
    assert not KEY_RE.match("community-alice--foo\n") and not VERSION_RE.match("1.0.0\n")


def test_version_with_a_trailing_newline_is_refused(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    set_manifest(ext, version="1.0.0\n")
    assert check(ext)


def test_key_and_folder_with_a_trailing_newline_are_refused(tmp_path):
    ext = make_data_extension(tmp_path, "alice", name="foo\n")
    set_manifest(ext, key="community-alice--foo\n")
    assert check(ext)
