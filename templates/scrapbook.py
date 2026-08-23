"""The y2k_scrapbook slide template, as HTML for the browser renderer.

The CSS is the supplied spec, unchanged where it was given: 1080x1080 pages,
80px padding, #faf7f2 ground, and a .highlight of #fce7f3 with 2px 8px padding,
4px radius and rotate(-1deg) on an inline-block.

What HTML buys over the SVG version of this same deck: the highlight is a real
inline-block, so it fits its phrase exactly instead of being positioned from an
estimated glyph width, and it wraps correctly when a marked phrase breaks across
two lines — the case the SVG renderer has to search for fragment by fragment.

Consumes the schema directly:

    {"theme": "y2k_scrapbook", "slides": [
      {"slide": 1, "headline": "...", "highlights": ["grown up."],
       "quote_box": {"author": "", "title": "", "text": ""},
       "decorations": ["cherry.png", "star.png"]}]}
"""
from __future__ import annotations

import html as _html
import re

# Decoration names in the schema are files. There is no sticker library, so each
# name maps to an inline SVG: no asset directory to ship, no broken-image box if
# a name arrives that nobody drew, and they stay crisp at any page size.
STICKERS: dict[str, str] = {
    "cherry.png": (
        '<svg viewBox="-40 -40 80 80" xmlns="http://www.w3.org/2000/svg">'
        '<path d="M -6 -18 C 2 -30, 14 -28, 18 -20" fill="none" stroke="#4E8C4A" stroke-width="3" stroke-linecap="round"/>'
        '<path d="M 18 -20 C 22 -26, 30 -26, 33 -21 C 28 -18, 22 -18, 18 -20 Z" fill="#4E8C4A"/>'
        '<circle cx="-8" cy="2" r="11" fill="#D8384A"/>'
        '<circle cx="12" cy="6" r="9" fill="#D8384A" opacity="0.92"/>'
        '<circle cx="-11" cy="-2" r="3" fill="#fff" opacity="0.55"/></svg>'
    ),
    "star.png": (
        '<svg viewBox="-24 -24 48 48" xmlns="http://www.w3.org/2000/svg">'
        '<polygon points="0 -16 4.7 -5.3 16 -4.9 7.4 2.0 10.2 13.0 0 6.6 -10.2 13.0 -7.4 2.0 -16 -4.9 -4.7 -5.3" fill="#E8A33E"/></svg>'
    ),
    "sparkle.png": (
        '<svg viewBox="-24 -24 48 48" xmlns="http://www.w3.org/2000/svg">'
        '<path d="M 0 -18 C 3 -5, 5 -3, 18 0 C 5 3, 3 5, 0 18 C -3 5, -5 3, -18 0 C -5 -3, -3 -5, 0 -18 Z" fill="#4A6FD4"/></svg>'
    ),
    "arrow.png": (
        '<svg viewBox="-30 -20 60 40" xmlns="http://www.w3.org/2000/svg">'
        '<path d="M -22 6 C -8 -12, 8 -12, 20 2" fill="none" stroke="#141414" stroke-width="3" stroke-linecap="round"/>'
        '<path d="M 20 2 L 9 0 M 20 2 L 16 -9" fill="none" stroke="#141414" stroke-width="3" stroke-linecap="round"/></svg>'
    ),
    "cursor.png": (
        '<svg viewBox="-4 -4 30 40" xmlns="http://www.w3.org/2000/svg">'
        '<path d="M 0 0 L 0 26 L 6 20 L 11 30 L 15 28 L 10 18 L 18 18 Z" fill="#141414" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>'
    ),
}

# Fixed margin positions, so a sticker never lands on a word.
SPOTS = [
    ("top: 96px;  left: 92px;",   "-14deg"),
    ("top: 150px; right: 88px;",  "11deg"),
    ("bottom: 190px; left: 74px;", "8deg"),
    ("bottom: 130px; right: 96px;", "-9deg"),
    ("top: 430px; right: 60px;",  "16deg"),
    ("top: 620px; left: 56px;",   "-12deg"),
]

CSS = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;800&display=swap');

@page { size: 1080px 1080px; margin: 0; }
* { box-sizing: border-box; }
body { margin: 0; }

.slide {
  width: 1080px;
  height: 1080px;
  page-break-after: always;
  position: relative;
  box-sizing: border-box;
  padding: 80px;
  background-color: #faf7f2;
  font-family: 'Inter', sans-serif;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.slide:last-child { page-break-after: auto; }

/* Two soft pastel blooms, the wash under the collage. */
.slide::before, .slide::after {
  content: ""; position: absolute; border-radius: 50%; z-index: 0;
}
.slide::before { width: 620px; height: 620px; background: #fce7f3; opacity: .55; top: -220px; right: -180px; }
.slide::after  { width: 560px; height: 560px; background: #d9f2dd; opacity: .5;  bottom: -200px; left: -160px; }

h1 { position: relative; z-index: 2; margin: 0; font-size: 84px; line-height: 1.08; font-weight: 800; color: #141414; letter-spacing: -0.02em; }
h1.small { font-size: 62px; }
p.body { position: relative; z-index: 2; margin: 28px 0 0; font-size: 27px; line-height: 1.5; color: #3A3733; max-width: 820px; }

/* Scrapbook Highlight Effect */
.highlight {
  background-color: #fce7f3;
  padding: 2px 8px;
  border-radius: 4px;
  transform: rotate(-1deg);
  display: inline-block;
}

/* Floating Sticker/Asset Placement */
.sticker { position: absolute; width: 60px; z-index: 10; }
.sticker svg { width: 100%; height: auto; display: block; }

/* The pasted quote card. */
.quote {
  position: relative; z-index: 2; margin-top: 44px;
  background: #fff; border: 1.5px solid #E4DDD2; border-radius: 18px;
  padding: 34px 38px; transform: rotate(-1.2deg);
  box-shadow: 0 14px 30px rgba(20,20,20,.10);
  max-width: 860px;
}
.quote .text   { font-size: 26px; line-height: 1.5; color: #3A3733; font-style: italic; margin: 0; }
.quote .author { margin: 20px 0 0; font-size: 23px; font-weight: 700; color: #141414; }
.quote .title  { margin: 4px 0 0; font-size: 15px; letter-spacing: .12em; text-transform: uppercase; color: #77706A; }

/* The generated hero image. A band rather than a full bleed: the copy has to
   stay on a flat ground to survive whatever the image model returned. */
.hero { position: relative; z-index: 1; margin: 0 -80px 34px; height: 340px; overflow: hidden; }
.hero img { width: 100%; height: 100%; object-fit: cover; display: block; }
.hero::after { content: ""; position: absolute; inset: 0; box-shadow: inset 0 -30px 40px -20px #faf7f2; }

.page-no { position: absolute; bottom: 44px; left: 0; right: 0; text-align: center; font-size: 19px; font-weight: 600; color: #77706A; z-index: 2; }
"""


def _esc(s: object) -> str:
    return _html.escape(str(s or ""), quote=False)


def _mark(headline: str, highlights: list[str] | None) -> str:
    """Wrap each highlighted phrase in a .highlight span.

    Longest first: highlighting "grown up." then "grown" would otherwise wrap a
    span that has already been wrapped and produce nested markup.
    """
    out = _esc(headline)
    for phrase in sorted(highlights or [], key=len, reverse=True):
        p = _esc(phrase)
        if not p:
            continue
        out = re.sub(
            f"(?<!>){re.escape(p)}",
            f'<span class="highlight">{p}</span>',
            out,
            count=1,
        )
    return out


def _stickers(names: list[str] | None) -> str:
    out = []
    for i, name in enumerate(names or []):
        svg = STICKERS.get(name) or STICKERS.get(f"{name}.png")
        if not svg:
            continue  # an unknown name draws nothing rather than a broken box
        pos, rot = SPOTS[i % len(SPOTS)]
        out.append(f'<div class="sticker" style="{pos} transform: rotate({rot});">{svg}</div>')
    return "".join(out)


def _slide(data: dict, index: int, total: int) -> str:
    headline = data.get("headline", "")
    hero = data.get("hero_data_uri")
    big = "" if len(headline) < 52 else " small"
    parts = []
    if hero:
        parts.append(f'<div class="hero"><img src="{hero}" alt=""></div>')
    parts.append(f'<h1 class="h{big}">{_mark(headline, data.get("highlights"))}</h1>')

    if data.get("body"):
        parts.append(f'<p class="body">{_esc(data["body"])}</p>')

    q = data.get("quote_box") or {}
    if q.get("text"):
        block = [f'<p class="text">&ldquo;{_esc(q["text"])}&rdquo;</p>']
        if q.get("author"):
            block.append(f'<p class="author">{_esc(q["author"])}</p>')
        if q.get("title"):
            block.append(f'<p class="title">{_esc(q["title"])}</p>')
        parts.append(f'<div class="quote">{"".join(block)}</div>')

    parts.append(_stickers(data.get("decorations")))
    if index > 0:
        parts.append(f'<div class="page-no">{index} / {total - 1}</div>')

    return f'<div class="slide">{"".join(parts)}</div>'


def attach_hero(deck: dict, image_path: str | None, slide_index: int = 0) -> dict:
    """Inline an image into one slide as a data URI.

    Inlined rather than linked because the renderer calls set_content() with no
    base URL, so a relative src has nothing to resolve against and would print
    an empty box. Data URIs make the document self-contained.
    """
    if not image_path:
        return deck
    import base64
    import mimetypes
    from pathlib import Path

    path = Path(image_path)
    if not path.exists():
        return deck
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    uri = f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"
    slides = deck.get("slides") or []
    if 0 <= slide_index < len(slides):
        slides[slide_index]["hero_data_uri"] = uri
    return deck


def build_html(deck: dict) -> str:
    """Schema dict -> a complete HTML document, one .slide per page."""
    slides = deck.get("slides") or []
    body = "".join(_slide(s, i, len(slides)) for i, s in enumerate(slides))
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )
