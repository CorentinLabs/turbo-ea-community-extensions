import base64
import json

import pytest
from conftest import keypair

from community.records import is_revoked, loads_strict, parse_publisher, parse_revoked


def pub(**obj):
    return json.dumps(obj).encode()


def test_valid_publisher():
    _, key = keypair()
    p, problems = parse_publisher(pub(github_id=7, login="alice", key=key), "alice")
    assert problems == [] and p.github_id == 7 and p.key == key


def test_publisher_login_must_match_file_and_be_lower_case():
    assert parse_publisher(pub(github_id=7, login="Alice", key=None), "alice")[1]
    assert parse_publisher(pub(github_id=7, login="bob", key=None), "alice")[1]


def test_publisher_rejects_bad_id_extra_fields_and_bad_keys():
    assert parse_publisher(pub(github_id="7", login="alice", key=None), "alice")[1]
    assert parse_publisher(pub(github_id=True, login="alice", key=None), "alice")[1]
    assert parse_publisher(pub(github_id=7, login="alice", key=None, admin=True), "alice")[1]
    short_key = base64.b64encode(b"not a key").decode()  # valid base64, not 32 bytes
    assert parse_publisher(pub(github_id=7, login="alice", key=short_key), "alice")[1]


def test_duplicate_json_keys_are_refused():
    data = b'{"github_id": 7, "login": "alice", "key": null, "github_id": 8}'
    assert parse_publisher(data, "alice")[1]


def test_nan_is_refused():
    import pytest

    from community.records import JSONProblemError

    with pytest.raises(JSONProblemError):
        loads_strict(b'{"a": NaN}', "x")


def revoked(**obj):
    return json.dumps({"extensions": [], "publishers": [], **obj}).encode()


def test_empty_revocations():
    lists, problems = parse_revoked(revoked())
    assert problems == [] and lists == {"revoked": [], "revoked_publishers": []}


def test_revocation_entries_and_matching():
    data = revoked(
        extensions=[
            {
                "key": "community-m--x",
                "versions": None,
                "reason": "Spam.",
                "revoked_at": "2026-12-14T10:00:00Z",
            },
            {
                "key": "local-m--y",
                "versions": ["1.0.0"],
                "reason": "Bad.",
                "revoked_at": "2026-12-14T10:00:00Z",
            },
        ],
        publishers=[
            {"publisher": "mallory", "reason": "Abuse.", "revoked_at": "2026-12-14T10:00:00Z"}
        ],
    )
    lists, problems = parse_revoked(data)
    assert problems == []
    assert is_revoked(lists, "community-m--x", "9.9.9", "m")
    assert is_revoked(lists, "local-m--y", "1.0.0", "m")
    assert not is_revoked(lists, "local-m--y", "1.0.1", "m")
    assert is_revoked(lists, "community-mallory--z", "1.0.0", "mallory")
    assert not is_revoked(lists, "community-alice--z", "1.0.0", "alice")


def test_bad_revocations_are_refused():
    assert parse_revoked(b"{}")[1]
    assert parse_revoked(revoked(extensions=[{"key": "x"}]))[1]
    bad_reason = {
        "key": "community-m--x",
        "versions": None,
        "reason": "see https://x.example",
        "revoked_at": "2026-12-14T10:00:00Z",
    }
    assert parse_revoked(revoked(extensions=[bad_reason]))[1]
    bad_versions = dict(bad_reason, reason="ok", versions=[])
    assert parse_revoked(revoked(extensions=[bad_versions]))[1]


# --- anchors: a trailing newline or control character never passes as a value ----------------


@pytest.mark.parametrize("suffix", ["\n", "\r", "\x00", "‮"])
def test_revocation_values_with_a_trailing_control_character_are_refused(suffix):
    entry = {
        "key": "community-m--x",
        "versions": ["1.0.0"],
        "reason": "Spam.",
        "revoked_at": "2026-12-14T10:00:00Z",
    }
    for field_name in ("key", "revoked_at"):
        bad = dict(entry, **{field_name: entry[field_name] + suffix})
        assert parse_revoked(revoked(extensions=[bad]))[1], field_name
    assert parse_revoked(revoked(extensions=[dict(entry, versions=["1.0.0" + suffix])]))[1]
    publisher = {
        "publisher": "mallory" + suffix,
        "reason": "x.",
        "revoked_at": "2026-12-14T10:00:00Z",
    }
    assert parse_revoked(revoked(publishers=[publisher]))[1]


def test_a_key_and_a_version_revocation_both_hit():
    data = revoked(
        extensions=[
            {
                "key": "community-alice--bar",
                "versions": None,
                "reason": "Bad content.",
                "revoked_at": "2026-12-14T10:00:00Z",
            },
            {
                "key": "community-alice--foo",
                "versions": ["1.0.0"],
                "reason": "Bad content.",
                "revoked_at": "2026-12-14T10:00:00Z",
            },
        ]
    )
    lists, problems = parse_revoked(data)
    assert problems == []
    assert is_revoked(lists, "community-alice--bar", "1.0.0", "alice")
    assert is_revoked(lists, "community-alice--foo", "1.0.0", "alice")
    assert not is_revoked(lists, "community-alice--foo", "1.0.1", "alice")


@pytest.mark.parametrize("value", ["alice\n", "alice\r", " alice", "alice\x00"])
def test_publisher_login_with_a_control_character_is_refused(value):
    assert parse_publisher(pub(github_id=7, login=value, key=None), "alice")[1]


def test_publisher_github_id_in_a_revocation_must_be_a_positive_int():
    base = {"publisher": "mallory", "reason": "x.", "revoked_at": "2026-12-14T10:00:00Z"}
    assert parse_revoked(revoked(publishers=[dict(base, github_id=404)]))[1] == []
    for bad in (0, -1, True, "404", 1.5):
        assert parse_revoked(revoked(publishers=[dict(base, github_id=bad)]))[1], bad
