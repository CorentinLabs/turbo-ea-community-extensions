import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools" / "scanners"))
from audit_ignores import ignore_args  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def write(tmp_path, body):
    p = tmp_path / "osv-scanner.toml"
    p.write_text(body)
    return p


def test_unexpired_entries_become_arguments(tmp_path):
    p = write(
        tmp_path,
        '[[IgnoredVulns]]\nid = "GHSA-a"\nignoreUntil = 2027-01-01T00:00:00Z\nreason = "x"\n'
        '[[IgnoredVulns]]\nid = "GHSA-b"\nignoreUntil = 2026-01-01T00:00:00Z\nreason = "x"\n',
    )
    assert ignore_args(p, datetime(2026, 12, 14, tzinfo=UTC)) == ["--ignore-vuln", "GHSA-a"]


@pytest.mark.parametrize(
    "body",
    [
        '[[IgnoredVulns]]\nid = "GHSA-a"\nreason = "x"\n',
        '[[IgnoredVulns]]\nid = "GHSA-a"\nignoreUntil = 2027-01-01T00:00:00Z\n',
        '[[IgnoredVulns]]\nid = "GHSA-a"\nignoreUntil = 2027-01-01\nreason = "x"\n',
    ],
)
def test_entries_need_an_expiry_and_a_reason(tmp_path, body):
    with pytest.raises(SystemExit):
        ignore_args(write(tmp_path, body), datetime(2026, 12, 14, tzinfo=UTC))


def test_committed_list_is_well_formed():
    ignore_args(ROOT / "tools" / "osv-scanner.toml", datetime(2026, 12, 14, tzinfo=UTC))
