"""HTML -> multipage PDF, rendered by a real browser.

Why this exists alongside the SVG renderers in the sibling TypeScript app: those
compose SVG by hand and approximate text width with a per-face glyph constant.
That is accurate enough to wrap a line and wrong enough that a highlighter drawn
behind a phrase drifts off it, that no two faces can be mixed safely, and that
flexbox, real font metrics and web fonts are all unavailable.

Chromium has a layout engine. Handing it HTML gets exact text measurement,
`display: inline-block` backgrounds that fit their words, downloadable fonts and
native gradients, shadows and transforms — for the cost of a 115MB browser and
about a second per render.

`page.pdf()` also emits the multipage PDF LinkedIn wants for a document post
directly, with no PNG-then-assemble step in between.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

# Chromium prints at 96 CSS px per inch. Sizes are passed in px so a 1080px page
# is exactly 1080 device pixels, not 1080 points rescaled.
DEFAULT_SIZE_PX = 1080


async def render_pdf(
    html: str,
    output_path: str | Path = "carousel.pdf",
    width_px: int = DEFAULT_SIZE_PX,
    height_px: int = DEFAULT_SIZE_PX,
) -> Path:
    """Render `html` to a PDF, one page per `.slide` element."""
    from playwright.async_api import async_playwright

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": width_px, "height": height_px})
        await page.set_content(html, wait_until="networkidle")

        # networkidle covers a webfont request being issued, but not the browser
        # finishing with it. Without this the first page can print in the
        # fallback face while later ones use the real one.
        try:
            await page.evaluate("document.fonts.ready")
        except Exception:
            pass

        await page.pdf(
            path=str(out),
            width=f"{width_px}px",
            height=f"{height_px}px",
            print_background=True,
            margin={"top": "0px", "right": "0px", "bottom": "0px", "left": "0px"},
        )
        await browser.close()

    return out


def render_pdf_sync(
    html: str,
    output_path: str | Path = "carousel.pdf",
    width_px: int = DEFAULT_SIZE_PX,
    height_px: int = DEFAULT_SIZE_PX,
) -> Path:
    """Blocking wrapper, for callers that are not already in an event loop."""
    return asyncio.run(render_pdf(html, output_path, width_px, height_px))
