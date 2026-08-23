"""Template tests. No browser, no network — the HTML string is the unit."""
from __future__ import annotations

from templates import scrapbook as sb

DECK = {
    "theme": "y2k_scrapbook",
    "slides": [{
        "slide": 1,
        "headline": "The platform everyone loves to mock has grown up.",
        "highlights": ["grown up."],
        "quote_box": {
            "author": "Tameka Bazile",
            "title": "Associate Director, Content Marketing",
            "text": "LinkedIn is one of the only platforms people have to actively relearn...",
        },
        "decorations": ["cherry.png", "star.png"],
    }],
}


def test_spec_css_values_are_present():
    css = sb.CSS
    for rule in ["1080px 1080px", "padding: 80px", "#faf7f2", "#fce7f3",
                 "padding: 2px 8px", "border-radius: 4px", "rotate(-1deg)",
                 "display: inline-block", "width: 60px", "z-index: 10"]:
        assert rule in css, rule


def test_highlight_wraps_only_the_phrase():
    out = sb._mark("The platform everyone loves to mock has grown up.", ["grown up."])
    assert '<span class="highlight">grown up.</span>' in out
    assert out.startswith("The platform everyone loves to mock has ")


def test_longest_phrase_first_avoids_nesting():
    """Highlighting 'grown' after 'grown up.' would nest one span inside another."""
    out = sb._mark("has grown up. really grown up.", ["grown up.", "grown"])
    assert out.count('class="highlight"') == 2
    assert "<span" not in out.split('<span class="highlight">')[1].split("</span>")[0]


def test_html_escaped_before_marking():
    out = sb._mark("Tools & <tags> matter", [])
    assert "&amp;" in out and "&lt;tags&gt;" in out


def test_unknown_sticker_draws_nothing():
    assert sb._stickers(["not-a-real-thing.png"]) == ""
    assert "svg" in sb._stickers(["cherry.png"])


def test_quote_box_renders_all_three_fields():
    html = sb.build_html(DECK)
    assert "Tameka Bazile" in html
    assert "Associate Director" in html
    assert "actively relearn" in html


def test_one_slide_element_per_slide():
    deck = {"slides": [{"headline": f"h{i}"} for i in range(5)]}
    assert sb.build_html(deck).count('class="slide"') == 5


def test_document_is_complete():
    html = sb.build_html(DECK)
    assert html.startswith("<!doctype html>") and html.rstrip().endswith("</html>")
