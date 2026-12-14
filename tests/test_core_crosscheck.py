"""Local cross-check: Turbo EA's own index parser accepts every entry the publisher writes.

Opt-in, never a CI dependency (core is a separate repository with its own dependencies):

    TURBO_EA_CORE_BACKEND=/path/to/turbo-ea/backend \\
    TURBO_EA_CORE_PYTHON=/path/to/a/python/with/core/deps \\
    python -m pytest tests/test_core_crosscheck.py

Builds an index with a data entry, a code entry (connector fixture, many grants) and both
revocation kinds, then runs core's ``parse_index`` and ``bundle_url`` on it in a subprocess.
"""

import json
import os
import subprocess
from datetime import timedelta

import pytest
from conftest import NOW, keypair, make_code_extension, set_manifest, write_publisher
from test_publish import H72, add_code, add_data, commit, index, run, world  # noqa: F401

CORE = os.environ.get("TURBO_EA_CORE_BACKEND")
CORE_PYTHON = os.environ.get("TURBO_EA_CORE_PYTHON")

pytestmark = pytest.mark.skipif(
    not (CORE and CORE_PYTHON), reason="set TURBO_EA_CORE_BACKEND and TURBO_EA_CORE_PYTHON"
)

CHECK = """
import json, sys
from app.services.extensions.community_catalog import bundle_url, parse_index
data = open(sys.argv[1], "rb").read()
idx = parse_index(data)
url = "https://raw.githubusercontent.com/o/r/dist/index.json"
print(json.dumps({
    "extensions": [e["key"] for e in idx.extensions],
    "revoked": [r["key"] for r in idx.revoked],
    "revoked_publishers": [r["publisher"] for r in idx.revoked_publishers],
    "urls": [bundle_url(url, e["key"], e["version"]) for e in idx.extensions],
}))
"""


def core_parse(path):
    r = subprocess.run(
        [CORE_PYTHON, "-c", CHECK, str(path)],
        cwd=CORE,
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "PYTHONPATH": CORE, "SECRET_KEY": "x" * 48},
    )
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_core_keeps_every_entry_and_revocation(world):  # noqa: F811
    repo = world[0]
    add_data(world, NOW - H72 - timedelta(hours=5))
    # A long description without a summary: the derived summary must satisfy core too.
    ext = add_data(world, NOW - H72 - timedelta(hours=4), login="carol", uid=303, name="long")
    set_manifest(ext, name="Long principles", description="Word " * 300 + "\nSecond line.")
    commit(repo, NOW - H72 - timedelta(hours=3))
    author = keypair()
    add_code(world, NOW - H72 - timedelta(hours=2), author)
    # A connector: many grants, outbound HTTP, secrets (contract 1a).
    dave = keypair()
    write_publisher(repo, "dave", 404, dave[1])
    make_code_extension(repo, "dave", dave[0], name="connector", fixture="code-connector")
    commit(repo, NOW - H72 - timedelta(hours=2))
    (repo / "revoked.json").write_text(
        json.dumps(
            {
                "extensions": [
                    {
                        "key": "local-mallory--x",
                        "versions": ["1.0.0"],
                        "reason": "Test.",
                        "revoked_at": "2026-12-01T10:00:00Z",
                    }
                ],
                "publishers": [
                    {
                        "publisher": "mallory",
                        "reason": "Spam.",
                        "revoked_at": "2026-12-01T10:00:00Z",
                    }
                ],
            }
        )
    )
    commit(repo, NOW - H72 - timedelta(hours=1))
    run(world)
    ours = index(world)
    keys = [e["key"] for e in ours["extensions"]]
    assert {
        "community-alice--cloud-principles",
        "community-carol--long",
        "local-bob--hello",
        "local-dave--connector",
    } <= set(keys)

    parsed = core_parse(world[1] / "index.json")
    assert parsed["extensions"] == keys, "core dropped an entry"
    assert parsed["revoked"] == ["local-mallory--x"]
    assert parsed["revoked_publishers"] == ["mallory"]
    for e, url in zip(ours["extensions"], parsed["urls"], strict=True):
        rel = f"bundles/{e['key']}/{e['key']}-{e['version']}.teax"
        assert url.endswith("/dist/" + rel)
        assert (world[1] / rel).is_file()
