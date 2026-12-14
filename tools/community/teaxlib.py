"""Load the vendored ``tools/teax.py`` (a byte-for-byte copy of core's) as a module."""

from __future__ import annotations

import contextlib
import importlib.util
import io
from functools import cache
from pathlib import Path
from types import ModuleType

TEAX_PATH = Path(__file__).resolve().parent.parent / "teax.py"


@cache
def teax() -> ModuleType:
    spec = importlib.util.spec_from_file_location("community_vendored_teax", TEAX_PATH)
    if spec is None or spec.loader is None:  # pragma: no cover - the file is in the repo
        raise RuntimeError(f"cannot load {TEAX_PATH}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def has_community_rules() -> bool:
    return callable(getattr(teax(), "community_problems", None))


def lint(src: Path) -> tuple[dict, list[str]]:
    """Run ``teax lint``'s checks on ``src``; return (processed manifest, problems).

    teax stops the process on a missing or unreadable manifest; that is turned into a
    problem here. Its printed output is captured, not shown.
    """
    out = io.StringIO()
    try:
        with contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
            manifest, _files, problems, _warnings = teax()._lint_source(src)
    except SystemExit:
        message = out.getvalue().strip().removeprefix("error: ")
        return {}, [f"teax lint: {message or 'failed'}"]
    except Exception as exc:  # noqa: BLE001 - a malformed manifest must fail, not crash
        return {}, [f"teax lint: could not check the manifest ({type(exc).__name__}: {exc})"]
    return manifest, [f"teax lint: {p}" for p in problems]


def community_problems(src: Path, manifest: dict) -> list[str]:
    """Core's shared data-only rules. Fails closed when the vendored teax predates them."""
    fn = getattr(teax(), "community_problems", None)
    if not callable(fn):
        return [
            "tools/teax.py has no community_problems(); the data-only rules cannot be checked "
            "(sync it from core: python tools/sync_teax.py --core <path-to-turbo-ea>)"
        ]
    try:
        found = fn(src, manifest)
    except Exception as exc:  # noqa: BLE001 - fail closed on input teax cannot read
        return [f"data-only rule: could not check ({type(exc).__name__}: {exc})"]
    return [f"data-only rule: {p}" for p in found]


def community_content_sheets() -> set[str]:
    sheets = getattr(teax(), "COMMUNITY_CONTENT_SHEETS", None)
    if sheets:
        return set(sheets)
    return set(teax().CONTENT_SHEETS) - {"Calculations", "Surveys"}


def verify_signature(payload: bytes, signature_b64: str, public_b64: str) -> bool:
    return bool(teax()._verify_signature(payload, signature_b64, public_b64))


def public_key_of(private_b64: str) -> str:
    import base64

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(private_b64, validate=True))
    return teax()._b64_public(private)
