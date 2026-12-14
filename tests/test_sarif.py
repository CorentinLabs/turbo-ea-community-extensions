import json

from community.sarif import failing_results, gate


def sarif(results, rules):
    return {
        "runs": [
            {
                "tool": {"driver": {"name": "CodeQL"}, "extensions": [{"rules": rules}]},
                "results": results,
            }
        ]
    }


def result(rule, level=None):
    r = {
        "ruleId": rule,
        "message": {"text": "found"},
        "locations": [
            {"physicalLocation": {"artifactLocation": {"uri": "a.py"}, "region": {"startLine": 3}}}
        ],
    }
    if level:
        r["level"] = level
    return r


RULES = [
    {"id": "py/high", "properties": {"security-severity": "7.5"}},
    {"id": "py/low", "properties": {"security-severity": "2.0"}},
    {"id": "py/note", "defaultConfiguration": {"level": "note"}},
    {"id": "py/err", "defaultConfiguration": {"level": "error"}},
]


def test_high_severity_and_errors_fail():
    out = failing_results(sarif([result("py/high"), result("py/err")], RULES))
    assert len(out) == 2 and out[0].startswith("a.py:3: py/high")


def test_low_severity_and_notes_pass():
    assert failing_results(sarif([result("py/low"), result("py/note")], RULES)) == []


def test_result_level_overrides_rule_default():
    assert failing_results(sarif([result("py/note", level="error")], RULES))


def test_bad_severity_value_is_not_a_crash():
    rules = [{"id": "x", "properties": {"security-severity": "high"}}]
    assert failing_results(sarif([result("x")], rules)) == []


def test_gate_reads_a_directory(tmp_path):
    (tmp_path / "python.sarif").write_text(json.dumps(sarif([result("py/high")], RULES)))
    (tmp_path / "other.txt").write_text("ignored")
    assert len(gate([tmp_path])) == 1
    assert gate([]) == []
