"""Fail a job on SARIF results at or above a threshold (used for CodeQL on pull requests).

A result fails the gate when its level is ``error`` or its rule's ``security-severity`` is
at least ``MIN_SECURITY_SEVERITY`` (4.0 = GitHub's "medium").
"""

from __future__ import annotations

import json
from pathlib import Path

MIN_SECURITY_SEVERITY = 4.0


def _rules(run: dict) -> dict[str, dict]:
    rules: dict[str, dict] = {}
    driver = (run.get("tool") or {}).get("driver") or {}
    for component in [driver, *((run.get("tool") or {}).get("extensions") or [])]:
        for rule in component.get("rules") or []:
            rules[rule.get("id", "")] = rule
    return rules


def failing_results(sarif: dict) -> list[str]:
    out = []
    for run in sarif.get("runs") or []:
        rules = _rules(run)
        for result in run.get("results") or []:
            rule = rules.get(result.get("ruleId", ""), {})
            props = rule.get("properties") or {}
            try:
                severity = float(props.get("security-severity", 0) or 0)
            except (TypeError, ValueError):
                severity = 0.0
            level = result.get("level") or (rule.get("defaultConfiguration") or {}).get("level")
            if level == "error" or severity >= MIN_SECURITY_SEVERITY:
                loc = (result.get("locations") or [{}])[0].get("physicalLocation") or {}
                path = (loc.get("artifactLocation") or {}).get("uri", "?")
                line = (loc.get("region") or {}).get("startLine", "?")
                text = (result.get("message") or {}).get("text", "")
                out.append(f"{path}:{line}: {result.get('ruleId')} ({severity or level}) {text}")
    return out


def gate(paths: list[Path]) -> list[str]:
    failures: list[str] = []
    for path in paths:
        files = sorted(path.glob("*.sarif")) if path.is_dir() else [path]
        for f in files:
            failures += failing_results(json.loads(f.read_text(encoding="utf-8")))
    return failures
