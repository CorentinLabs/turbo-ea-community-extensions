"""Checks on text that people read: listing text in the catalogue, and text inside packs."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from community.limits import MAX_DESCRIPTION_LENGTH, MAX_NAME_LENGTH, MAX_SUMMARY_LENGTH

# Characters that change how text is displayed without being visible: bidirectional
# overrides and isolates (Trojan Source), zero-width joiners and spaces, the BOM, and the
# fillers that render as nothing. Every Unicode "format" character (category Cf) is refused
# as well; these are listed so the message can name them.
INVISIBLE_CHARS = {
    "\u061c": "ARABIC LETTER MARK",
    "\u115f": "HANGUL CHOSEONG FILLER",
    "\u1160": "HANGUL JUNGSEONG FILLER",
    "\u17b4": "KHMER VOWEL INHERENT AQ",
    "\u17b5": "KHMER VOWEL INHERENT AA",
    "\u180e": "MONGOLIAN VOWEL SEPARATOR",
    "\u200b": "ZERO WIDTH SPACE",
    "\u200c": "ZERO WIDTH NON-JOINER",
    "\u200d": "ZERO WIDTH JOINER",
    "\u200e": "LEFT-TO-RIGHT MARK",
    "\u200f": "RIGHT-TO-LEFT MARK",
    "\u202a": "LEFT-TO-RIGHT EMBEDDING",
    "\u202b": "RIGHT-TO-LEFT EMBEDDING",
    "\u202c": "POP DIRECTIONAL FORMATTING",
    "\u202d": "LEFT-TO-RIGHT OVERRIDE",
    "\u202e": "RIGHT-TO-LEFT OVERRIDE",
    "\u2060": "WORD JOINER",
    "\u2066": "LEFT-TO-RIGHT ISOLATE",
    "\u2067": "RIGHT-TO-LEFT ISOLATE",
    "\u2068": "FIRST STRONG ISOLATE",
    "\u2069": "POP DIRECTIONAL ISOLATE",
    "\u3164": "HANGUL FILLER",
    "\ufeff": "ZERO WIDTH NO-BREAK SPACE (BOM)",
    "\uffa0": "HALFWIDTH HANGUL FILLER",
    "\u00ad": "SOFT HYPHEN",
    "\u034f": "COMBINING GRAPHEME JOINER",
    "\u2028": "LINE SEPARATOR",
    "\u2029": "PARAGRAPH SEPARATOR",
}

# Turbo EA's HIDDEN_CHARACTERS (bundle.py, mirrored in the vendored teax.py and used by the
# catalogue parser): an index entry whose name, summary or description holds one of these is
# dropped by every instance. Every one of them is in INVISIBLE_CHARS and is refused in listing
# text (strict); tests/test_text.py pins that against teax.

# A listing name is plain: ASCII letters, digits, spaces and a little punctuation.
_PLAIN_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .,:;()&'+/!?#_-]*\Z")

# Listing text must not advertise anywhere: no scheme URL, no www., no bare domain with a
# common top-level domain, no e-mail address, no HTML tag, no markdown link or image.
_URL_PATTERNS = [
    (re.compile(r"[a-z][a-z0-9+.\-]{1,20}://", re.IGNORECASE), "a URL"),
    (re.compile(r"\bwww\.", re.IGNORECASE), "a web address"),
    (
        re.compile(
            r"\b[a-z0-9][a-z0-9\-]{0,62}\.(?:com|net|org|io|xyz|info|biz|ru|cn|top|app|dev|co"
            r"|me|ly|gg|link|click|site|online|shop|store|live|ai|tk|ml|ga|cf|gq|us|uk|de|fr)"
            r"\b",
            re.IGNORECASE,
        ),
        "a domain name",
    ),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "an e-mail address"),
    (re.compile(r"\b(?:javascript|data|vbscript|file|mailto|tel):", re.IGNORECASE), "a URI"),
    (re.compile(r"<\s*[a-z!/?]", re.IGNORECASE), "HTML markup"),
    (re.compile(r"\[[^\]]*\]\s*\("), "a markdown link"),
    (re.compile(r"\[[^\]]*\]\s*\["), "a markdown reference link"),
]

_SCHEME_URL = re.compile(r"([a-z][a-z0-9+.\-]{1,20})://", re.IGNORECASE)
_SCHEMELESS_DANGEROUS = re.compile(
    r"\b(?:javascript:|vbscript:|data:[a-z]+/[a-z0-9.+-]+[;,]|file:/)", re.IGNORECASE
)


# Joiners and directional marks that Persian, Hindi, Arabic, Hebrew and emoji sequences need
# to render correctly. Text inside content files keeps them. Listing text (name, summary,
# description) and revocation reasons refuse them: Turbo EA's catalogue drops an entry that
# carries one. Overrides, embeddings and isolates (the Trojan Source characters) are refused
# everywhere.
SCRIPT_MARKS = {"\u200c", "\u200d", "\u200e", "\u200f", "\u061c", "\u00ad"}


def invisible_char_problems(where: str, text: str, *, strict: bool = False) -> list[str]:
    """Bidirectional controls, zero-width and other format characters in ``text``.

    ``strict`` refuses the script marks in ``SCRIPT_MARKS`` as well.
    """
    found: dict[str, int] = {}
    for ch in text:
        if not strict and ch in SCRIPT_MARKS:
            continue
        if ch in INVISIBLE_CHARS or unicodedata.category(ch) == "Cf":
            found[ch] = found.get(ch, 0) + 1
    return [
        f"{where} contains U+{ord(ch):04X} "
        f"{INVISIBLE_CHARS.get(ch, unicodedata.name(ch, 'FORMAT CHARACTER'))} ({count}x)"
        for ch, count in sorted(found.items())
    ]


def control_char_problems(where: str, text: str, *, allow_newlines: bool) -> list[str]:
    allowed = {"\n"} if allow_newlines else set()
    bad = sorted(
        {
            ch
            for ch in text
            if ch not in allowed and unicodedata.category(ch) in ("Cc", "Co", "Cs", "Cn")
        }
    )
    return [f"{where} contains control or unassigned character U+{ord(ch):04X}" for ch in bad]


def link_problems(where: str, text: str) -> list[str]:
    problems = []
    for pattern, what in _URL_PATTERNS:
        if pattern.search(text):
            problems.append(f"{where} contains {what}; listing text may not link anywhere")
    return problems


def name_problems(name: Any) -> list[str]:
    if not isinstance(name, str) or not name.strip():
        return ["manifest name must be a non-empty string"]
    problems = invisible_char_problems("name", name, strict=True)
    problems += control_char_problems("name", name, allow_newlines=False)
    if len(name) > MAX_NAME_LENGTH:
        problems.append(f"name is longer than {MAX_NAME_LENGTH} characters")
    if unicodedata.normalize("NFKC", name) != name:
        problems.append("name changes under Unicode NFKC normalisation; use plain characters")
    if not _PLAIN_NAME.fullmatch(name):
        problems.append(
            "name may contain only ASCII letters, digits, spaces and . , : ; ( ) & ' + / ! ? # _ -"
            " and must start with a letter or digit"
        )
    if name != name.strip() or "  " in name:
        problems.append("name has leading, trailing or doubled spaces")
    problems += link_problems("name", name)
    return problems


def free_text_problems(where: str, text: Any, max_length: int, *, multiline: bool) -> list[str]:
    """Listing text and reasons, held to Turbo EA's catalogue rule (``_is_text``) or stricter:
    non-empty, no leading or trailing whitespace, no control character (a newline only when
    ``multiline``), none of core's hidden characters, and no link."""
    if not isinstance(text, str) or not text.strip():
        return [f"{where} must be a non-empty string"]
    problems = invisible_char_problems(where, text, strict=True)
    problems += control_char_problems(where, text, allow_newlines=multiline)
    if text != text.strip():
        problems.append(f"{where} has leading or trailing spaces or line breaks")
    if len(text) > max_length:
        problems.append(f"{where} is longer than {max_length} characters ({len(text)})")
    problems += link_problems(where, text)
    return problems


def listing_summary(manifest: dict[str, Any]) -> str:
    """The one-line summary shown in the catalogue.

    ``summary`` in the manifest when present, else the description's first line, cut at the
    last space before the cap.
    """
    summary = manifest.get("summary")
    if isinstance(summary, str) and summary.strip():
        return summary.strip()
    description = str(manifest.get("description") or "").strip()
    first = description.splitlines()[0].strip() if description else ""
    if len(first) <= MAX_SUMMARY_LENGTH:
        return first
    cut = first[: MAX_SUMMARY_LENGTH - 1].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:") + "…"


def listing_problems(manifest: dict[str, Any], *, multiline_description: bool = True) -> list[str]:
    """Everything wrong with the text a listing shows in the catalogue.

    A data extension's description is one line (``multiline_description=False``): Turbo EA's
    data-only rules refuse a line break in it.
    """
    problems = name_problems(manifest.get("name"))
    description = manifest.get("description")
    problems += free_text_problems(
        "description", description, MAX_DESCRIPTION_LENGTH, multiline=multiline_description
    )
    if not multiline_description and isinstance(description, str) and "\n" in description:
        problems.append(
            "description: a data extension's description is a single line (Turbo EA refuses "
            "line breaks in it); put longer text in README.md"
        )
    if "summary" in manifest:
        problems += free_text_problems(
            "summary", manifest.get("summary"), MAX_SUMMARY_LENGTH, multiline=False
        )
    return problems


def _walk_strings(value: Any, path: str):
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _walk_strings(str(k), f"{path}.<key>")
            yield from _walk_strings(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _walk_strings(v, f"{path}[{i}]")


def content_text_problems(where: str, value: Any) -> list[str]:
    """Text inside a pack: every URL is https, and nothing invisible or bidirectional."""
    problems: list[str] = []
    for path, text in _walk_strings(value, where):
        for match in _SCHEME_URL.finditer(text):
            if match.group(1).lower() != "https":
                problems.append(
                    f"{path}: URL with scheme {match.group(1)!r}; only https:// is allowed"
                )
        if _SCHEMELESS_DANGEROUS.search(text):
            problems.append(f"{path}: contains a javascript:, vbscript:, data: or file: URI")
        problems += invisible_char_problems(path, text)
        problems += control_char_problems(path, text, allow_newlines=True)
        if len(problems) > 50:
            problems.append(f"{where}: more problems not shown")
            break
    return problems


def document_text_problems(where: str, text: str, *, links: bool = True) -> list[str]:
    """Any submitted text file: no invisible or bidirectional characters, no control
    characters; for documents (``links``) every link is https as well."""
    problems: list[str] = []
    for match in _SCHEME_URL.finditer(text) if links else ():
        # XML namespace names (xmlns="http://www.w3.org/2000/svg") are identifiers, not links.
        if text.startswith("http://www.w3.org/", match.start()):
            continue
        if match.group(1).lower() != "https":
            problems.append(
                f"{where}: URL with scheme {match.group(1)!r}; only https:// is allowed"
            )
    if links and _SCHEMELESS_DANGEROUS.search(text):
        problems.append(f"{where}: contains a javascript:, vbscript:, data: or file: URI")
    problems += invisible_char_problems(where, text)
    allowed_controls = {"\n", "\t", "\r"}
    bad = sorted({c for c in text if c not in allowed_controls and unicodedata.category(c) == "Cc"})
    problems += [f"{where} contains control character U+{ord(c):04X}" for c in bad]
    return problems
