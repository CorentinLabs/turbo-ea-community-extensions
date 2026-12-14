from community.text import (
    content_text_problems,
    document_text_problems,
    listing_problems,
    listing_summary,
    name_problems,
)


def manifest(**over):
    base = {"name": "ISO 27001 controls", "description": "The Annex A controls as principles."}
    base.update(over)
    return base


def test_plain_listing_passes():
    assert listing_problems(manifest()) == []


def test_name_with_bidi_override_is_refused():
    problems = name_problems("Safe‮exe.txt")
    assert any("RIGHT-TO-LEFT OVERRIDE" in p for p in problems)


def test_name_with_zero_width_space_is_refused():
    assert any("ZERO WIDTH SPACE" in p for p in name_problems("Pay​Pal tools"))


def test_name_with_zero_width_joiner_is_refused_even_though_text_allows_it():
    assert any("ZERO WIDTH JOINER" in p for p in name_problems("Tool‍kit"))


def test_name_that_changes_under_nfkc_is_refused():
    # Fullwidth letters normalise to ASCII.
    assert any("NFKC" in p for p in name_problems("ＡＢＣ pack"))


def test_name_with_non_ascii_letters_is_refused():
    assert name_problems("Сloud pack")  # Cyrillic С, a homoglyph of C


def test_name_with_control_character_is_refused():
    assert any("U+0007" in p for p in name_problems("Bell\x07"))


def test_name_too_long_is_refused():
    assert any("longer than" in p for p in name_problems("a" * 81))


def test_name_with_domain_is_refused():
    assert any("domain" in p for p in name_problems("Get it at spam.xyz"))


def test_url_in_summary_is_refused():
    problems = listing_problems(manifest(summary="Visit https://example.org now"))
    assert any("summary contains a URL" in p for p in problems)


def test_url_markdown_and_html_in_description_are_refused():
    for text in (
        "see www.example.org",
        "click [here](x)",
        "<a href=x>x</a>",
        "mail me@example.org",
        "run javascript:alert(1)",
    ):
        assert listing_problems(manifest(description=text)), text


def test_listing_text_refuses_joiners_and_marks_that_turbo_ea_hides():
    # Turbo EA's catalogue drops an entry whose text carries a zero-width joiner or a
    # directional mark, so listing text refuses them; text inside a pack keeps them.
    text = "می‌خواهم ‏مرحبا"
    assert listing_problems(manifest(description=text))
    assert listing_problems(manifest(description="مرحبا بالعالم")) == []
    assert content_text_problems("c", {"a": text}) == []


def test_listing_text_must_be_trimmed():
    for text in (" lead", "trail ", "trail\n"):
        assert any("leading or trailing" in p for p in listing_problems(manifest(description=text)))


def test_data_description_is_one_line():
    m = manifest(description="One.\nTwo.")
    assert listing_problems(m) == []
    assert any("single line" in p for p in listing_problems(m, multiline_description=False))


def test_description_refuses_isolates():
    assert listing_problems(manifest(description="abc⁦def⁩"))


def test_description_too_long():
    assert any("longer than 2000" in p for p in listing_problems(manifest(description="x " * 1001)))


def test_summary_derived_from_description_is_capped():
    long = "word " * 60
    summary = listing_summary({"description": long})
    assert len(summary) <= 160 and summary.endswith("…")
    assert listing_summary({"description": "Short.\nSecond line"}) == "Short."
    assert listing_summary({"summary": "Own", "description": "x"}) == "Own"


def test_content_urls_must_be_https():
    payload = {"Cards": [{"description": "see http://insecure.example", "x": "https://ok.example"}]}
    problems = content_text_problems("content/a.json", payload)
    assert len(problems) == 1 and "'http'" in problems[0]


def test_content_refuses_javascript_and_data_uris_but_not_the_word_data():
    assert content_text_problems("c", {"a": "javascript:alert(1)"})
    assert content_text_problems("c", {"a": "data:text/html;base64,AAAA"})
    assert content_text_problems("c", {"a": "Master data: owned by finance"}) == []


def test_content_refuses_bidi_in_keys_and_values():
    assert content_text_problems("c", {"a‮": "x"})
    assert content_text_problems("c", {"a": ["ok", "x‮y"]})


def test_documents_allow_https_and_xml_namespaces_and_refuse_http():
    assert document_text_problems("README.md", "see https://example.org") == []
    assert document_text_problems("logo.svg", 'xmlns="http://www.w3.org/2000/svg"') == []
    assert document_text_problems("README.md", "see http://example.org")
    # code files are not link-checked, only for invisible characters
    assert document_text_problems("a.js", "fetch('http://x')", links=False) == []
    assert document_text_problems("a.py", "x = 1  # ‮", links=False)
