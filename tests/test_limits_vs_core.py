"""Our rules are never looser than Turbo EA's: every limit at core's boundary.

Pinned against the vendored tools/teax.py (core's data-only rules, mirrored from bundle.py).
The catalogue parser's own limits are compared in tests/test_core_crosscheck.py (opt-in).
"""

import json

import pytest
from conftest import make_data_extension, set_manifest

from community import limits, teaxlib
from community.extension import validate_extension
from community.text import free_text_problems, listing_problems, name_problems

T = teaxlib.teax()


def check(ext):
    return validate_extension(ext, "alice", None)[1]


def test_numbers_are_at_most_cores():
    assert limits.MAX_NAME_LENGTH <= T.COMMUNITY_MAX_NAME
    assert limits.MAX_DESCRIPTION_LENGTH <= T.COMMUNITY_MAX_DESCRIPTION
    assert limits.MAX_CONTENT_ROWS <= T.COMMUNITY_MAX_ROWS
    assert limits.MAX_DATA_SOURCE_BYTES <= T.COMMUNITY_MAX_UNPACKED_BYTES
    assert limits.VERSION_RE.pattern == T._COMMUNITY_VERSION.pattern


@pytest.mark.parametrize("ch", sorted(T.HIDDEN_CHARACTERS), ids=lambda c: f"U+{ord(c):04X}")
def test_every_hidden_character_is_refused_in_listing_text(ch):
    assert name_problems(f"Ab{ch}c")
    assert free_text_problems("summary", f"a{ch}b", 160, multiline=False)
    assert free_text_problems("description", f"a{ch}b", 2000, multiline=True)
    assert free_text_problems("reason", f"a{ch}b", 300, multiline=False)


def test_name_boundary():
    assert name_problems("N" * limits.MAX_NAME_LENGTH) == []
    assert name_problems("N" * (limits.MAX_NAME_LENGTH + 1))


def test_summary_and_description_boundaries():
    base = {"name": "Plain"}
    at = "d" * limits.MAX_DESCRIPTION_LENGTH
    assert listing_problems({**base, "description": at}, multiline_description=False) == []
    assert listing_problems({**base, "description": at + "d"})
    s = "s" * limits.MAX_SUMMARY_LENGTH
    assert listing_problems({**base, "description": "d", "summary": s}) == []
    assert listing_problems({**base, "description": "d", "summary": s + "s"})


def test_data_description_at_cores_limit_passes_and_a_line_break_is_refused(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    set_manifest(ext, description="d" * T.COMMUNITY_MAX_DESCRIPTION)
    assert check(ext) == []
    set_manifest(ext, description="One.\nTwo.")
    problems = check(ext)
    assert any("single line" in p for p in problems)
    assert any("teax lint" in p and "description" in p for p in problems)  # core agrees


@pytest.mark.parametrize(
    "field,max_length", [("vendor", 100), ("license", 100), ("changelog", 200)]
)
def test_vendor_license_changelog_follow_core(tmp_path, field, max_length):
    assert max_length == {"vendor": T.COMMUNITY_MAX_NAME, "license": T.COMMUNITY_MAX_NAME}.get(
        field, T.COMMUNITY_MAX_HELP
    )
    ext = make_data_extension(tmp_path, "alice")
    set_manifest(ext, **{field: "v" * max_length})
    assert check(ext) == []
    set_manifest(ext, **{field: "v" * (max_length + 1)})
    assert any(field in p for p in check(ext))
    set_manifest(ext, **{field: "two\nlines"})
    assert any(field in p for p in check(ext))


def test_homepage_must_be_https(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    set_manifest(ext, homepage="https://example.org/pack")
    assert check(ext) == []
    set_manifest(ext, homepage="http://example.org/pack")
    assert any("homepage" in p for p in check(ext))


def test_row_boundary(tmp_path):
    ext = make_data_extension(tmp_path, "alice")
    rows = [{"title": f"P{i}", "description": "d"} for i in range(T.COMMUNITY_MAX_ROWS)]
    (ext / "content/principles.json").write_text(json.dumps({"Principles": rows}))
    assert not any("rows" in p for p in check(ext))
    rows.append({"title": "extra", "description": "d"})
    (ext / "content/principles.json").write_text(json.dumps({"Principles": rows}))
    assert any("rows" in p for p in check(ext))


@pytest.mark.parametrize("version", ["1.0", "01.0.0", "1.0.0-rc.1", "1.0.0\n", "1000000.0.0"])
def test_versions_core_refuses_are_refused(tmp_path, version):
    ext = make_data_extension(tmp_path, "alice")
    set_manifest(ext, version=version)
    assert check(ext)
