"""Static checks on the repository's own workflows and the vendored teax.py."""

import hashlib
import re
from pathlib import Path

import pytest

from community import teaxlib
from community.limits import REQUIRED_CHECKS
from community.records import parse_revoked

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)(.*)$")
PINNED = re.compile(r"^[\w.-]+/[\w.-]+(?:/[\w./-]+)?@[0-9a-f]{40}$")


def jobs(text):
    """Map job id -> its lines (jobs sit at two spaces under `jobs:`)."""
    out, current, inside = {}, None, False
    for line in text.splitlines():
        if line.startswith("jobs:"):
            inside = True
            continue
        if inside and re.match(r"^\S", line):
            inside = False
        if inside and (m := re.match(r"^  ([\w-]+):\s*$", line)):
            current = m.group(1)
            out[current] = []
        elif inside and current:
            out[current].append(line)
    return out


def test_there_are_workflows():
    assert len(WORKFLOWS) >= 7


@pytest.mark.parametrize("wf", WORKFLOWS, ids=lambda p: p.name)
def test_every_action_is_pinned_to_a_sha_with_a_version(wf):
    for line in wf.read_text().splitlines():
        if m := USES.match(line):
            ref, rest = m.groups()
            assert PINNED.match(ref), f"{wf.name}: {ref} is not pinned to a full SHA"
            assert re.search(r"#\s*v\d", rest), f"{wf.name}: {ref} lacks a version comment"


@pytest.mark.parametrize("wf", WORKFLOWS, ids=lambda p: p.name)
def test_defaults_and_jobs_are_least_privilege(wf):
    text = wf.read_text()
    assert re.search(r"^permissions: \{\}$", text, re.M), f"{wf.name}: no top-level {{}}"
    assert re.search(r"^concurrency:", text, re.M), f"{wf.name}: no concurrency group"
    assert "pull_request_target" not in re.sub(r"#.*", "", text)
    found = jobs(text)
    assert found, wf.name
    for job, lines in found.items():
        body = "\n".join(lines)
        assert re.search(r"^    permissions:", body, re.M), f"{wf.name}:{job} no permissions"
        assert re.search(r"^    timeout-minutes: \d+", body, re.M), f"{wf.name}:{job} no timeout"


@pytest.mark.parametrize("wf", WORKFLOWS, ids=lambda p: p.name)
def test_every_checkout_drops_credentials(wf):
    lines = wf.read_text().splitlines()
    for i, line in enumerate(lines):
        if "actions/checkout@" in line:
            window = "\n".join(lines[i : i + 8])
            assert "persist-credentials: false" in window, f"{wf.name}:{i + 1}"


def test_only_publish_uses_a_secret():
    for wf in WORKFLOWS:
        code = re.sub(r"#.*", "", wf.read_text())
        if wf.name == "publish.yml":
            assert "secrets.COMMUNITY_SIGNING_KEY" in code
            assert re.search(r"^    environment:\s*publish\s*$", code, re.M)
            assert len(re.findall(r"secrets\.", code)) == 1
        else:
            assert "secrets." not in code, wf.name


def test_required_checks_are_job_names_in_their_workflow():
    for check, path in REQUIRED_CHECKS.items():
        text = (ROOT / path).read_text()
        if m := re.fullmatch(r"CodeQL \((\w+)\)", check):
            assert "name: CodeQL (${{ matrix.language }})" in text
            assert re.search(rf"language: \[[^\]]*\b{m.group(1)}\b", text)
        else:
            assert re.search(rf"^    name: {re.escape(check)}$", text, re.M), check


def test_required_checks_are_listed_in_owner_setup():
    doc = (ROOT / "docs" / "owner-setup.md").read_text()
    for check in REQUIRED_CHECKS:
        assert f"\n  {check}\n" in doc, check


def test_vendored_teax_matches_core_ref():
    ref = dict(
        line.split("=", 1)
        for line in (ROOT / "tools" / "core-ref.txt").read_text().splitlines()
        if line and not line.startswith("#")
    )
    digest = hashlib.sha256((ROOT / "tools" / "teax.py").read_bytes()).hexdigest()
    assert digest == ref["sha256"]
    assert ref["path"] == "scripts/extension-tools/teax.py"


def test_vendored_teax_has_the_community_rules():
    assert teaxlib.has_community_rules()


def test_committed_revocation_list_is_valid():
    _, problems = parse_revoked((ROOT / "revoked.json").read_bytes())
    assert problems == []


def test_dependabot_covers_pip_and_actions():
    text = (ROOT / ".github" / "dependabot.yml").read_text()
    assert 'package-ecosystem: "pip"' in text or "package-ecosystem: pip" in text
    assert "github-actions" in text
