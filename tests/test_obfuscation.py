import base64
import os

from community.obfuscation import obfuscation_problems


def test_readable_source_passes():
    text = "def add(a, b):\n    return a + b\n" * 50
    assert obfuscation_problems("backend/x.py", text) == []


def test_minified_line_is_refused():
    text = "var a=1;" * 100
    assert any("minified" in p for p in obfuscation_problems("frontend/entry.js", text))


def test_average_line_length_is_refused():
    line = "x = " + "1 + " * 40 + "1\n"
    assert any("average line" in p for p in obfuscation_problems("a.py", line * 30))


def test_embedded_base64_blob_is_refused():
    blob = base64.b64encode(os.urandom(400)).decode()
    text = (
        "PAYLOAD = (\n"
        + "\n".join(f'    "{blob[i : i + 300]}"' for i in range(0, 300, 300))
        + "\n)\n"
    )
    assert any("opaque run" in p for p in obfuscation_problems("a.py", text))


def test_escape_built_strings_are_refused():
    text = 's = "' + "\\x41" * 30 + '"\n'
    assert any("escapes" in p for p in obfuscation_problems("a.py", text))


def test_other_file_types_are_not_checked():
    assert obfuscation_problems("README.md", "x" * 5000) == []


def test_high_entropy_file_is_refused():
    import random

    rng = random.Random(1)
    alphabet = "".join(chr(c) for c in range(33, 127))
    lines = ["".join(rng.choice(alphabet) for _ in range(70)) for _ in range(40)]
    problems = obfuscation_problems("a.js", "\n".join(lines))
    assert any("entropy" in p for p in problems)
