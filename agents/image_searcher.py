"""Stage 2 — find a real photograph for the parsed domain, and download it.

Three providers, tried in order: Pexels, then Unsplash, then Tavily.

The order is not arbitrary. Tavily is a general web search wearing an image-search
hat — its "images" are whatever the matching pages happen to contain. Measured on
six generic queries it produced a publishable photo twice; the first live run
returned a product screenshot carrying another company's branding, then an
istockphoto preview, then a shutterstock preview. Pexels and Unsplash return
licensed photography by definition and expose a direct download URL, so when
either key is present the reference-grounded path fires almost every time.

Tavily stays as the last resort because it needs no additional signup, so the
pipeline still works on a machine that has only the keys it started with.

Two things learned the hard way, both still encoded:

1. Tavily results are filtered to hosts that publish freely-licensed photography.
   Provider results skip that host check — they are licensed by definition, and a
   CDN change would otherwise silently reject them — but the watermark blocklist
   applies to every source as a backstop.

2. Image URLs rot, hotlink-block, or point at an HTML page. So candidates are
   walked in order rather than trusting the first, and the content-type is
   verified before any bytes are written.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import requests

import config

TAVILY_URL = "https://api.tavily.com/search"
PEXELS_URL = "https://api.pexels.com/v1/search"
UNSPLASH_URL = "https://api.unsplash.com/search/photos"

REQUEST_TIMEOUT = 30

FREE_HOSTS = (
    "unsplash.com", "images.unsplash.com",
    "pexels.com", "images.pexels.com",
    "pixabay.com", "cdn.pixabay.com",
    "stocksnap.io", "burst.shopifycdn.com",
)
WATERMARKED = (
    "shutterstock", "istockphoto", "gettyimages", "alamy",
    "dreamstime", "123rf", "depositphotos", "adobestock", "stock.adobe",
)

MAX_BYTES = 12 * 1024 * 1024
MIN_BYTES = 1024


def _watermarked(url: str) -> bool:
    """True for a stock library that stamps its previews. Applies to every source."""
    return any(w in url.lower() for w in WATERMARKED)


def _publishable(url: str) -> bool:
    """Whether an UNVERIFIED url (i.e. from Tavily) is safe to publish.

    Provider results bypass this — see the module docstring — but they are still
    checked against the watermark blocklist.
    """
    if _watermarked(url):
        return False
    return any(h in url.lower() for h in FREE_HOSTS)


def _search_pexels(query: str, limit: int) -> list[dict]:
    """Pexels. `src.large` is the direct download URL."""
    response = requests.get(
        PEXELS_URL,
        headers={"Authorization": config.PEXELS_API_KEY},
        params={"query": query, "per_page": limit, "orientation": "landscape"},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    out: list[dict] = []
    for photo in response.json().get("photos", []) or []:
        url = (photo.get("src") or {}).get("large")
        if url:
            out.append({
                "url": url,
                "description": photo.get("alt") or None,
                "provider": "pexels",
                "credit": photo.get("photographer"),
            })
    return out


def _search_unsplash(query: str, limit: int) -> list[dict]:
    """Unsplash. `urls.regular` is the direct download URL."""
    response = requests.get(
        UNSPLASH_URL,
        headers={"Authorization": f"Client-ID {config.UNSPLASH_API_KEY}"},
        params={"query": query, "per_page": limit, "orientation": "landscape"},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    out: list[dict] = []
    for photo in response.json().get("results", []) or []:
        url = (photo.get("urls") or {}).get("regular")
        if url:
            out.append({
                "url": url,
                "description": photo.get("alt_description") or None,
                "provider": "unsplash",
                "credit": ((photo.get("user") or {}).get("name")),
            })
    return out


def _search_tavily(query: str, limit: int) -> list[dict]:
    """Tavily. General web search, so the results need the host allowlist."""
    response = requests.post(
        TAVILY_URL,
        headers={"Authorization": f"Bearer {config.TAVILY_API_KEY}"},
        json={
            "query": query,
            "include_images": True,
            "include_image_descriptions": True,
            "search_depth": "basic",
            "max_results": 10,
        },
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    out: list[dict] = []
    for item in response.json().get("images", []) or []:
        url = item if isinstance(item, str) else (item or {}).get("url")
        description = None if isinstance(item, str) else (item or {}).get("description")
        if url and _publishable(url):
            out.append({"url": url, "description": description,
                        "provider": "tavily", "credit": None})
    return out


def search_images(query: str, limit: int = 8) -> list[dict]:
    """Walk the providers in order and return the first non-empty result set.

    A provider with no key is skipped rather than attempted. A provider that
    errors is logged past, not raised through: one unreachable API should cost a
    fall-through, not the image.
    """
    chain = (
        ("pexels", config.PEXELS_API_KEY, _search_pexels),
        ("unsplash", config.UNSPLASH_API_KEY, _search_unsplash),
        ("tavily", config.TAVILY_API_KEY, _search_tavily),
    )

    for name, key, search in chain:
        if not key:
            continue
        try:
            found = search(query, limit)
        except Exception as err:
            print(f"    [{name}] failed: {err}", flush=True)
            continue
        # The watermark blocklist is the one check every source gets.
        found = [p for p in found if not _watermarked(p["url"])]
        if found:
            return found[:limit]

    return []


def _safe_name(url: str, content_type: str) -> str:
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}.get(
        content_type.split(";")[0].strip(), ".jpg"
    )
    stem = re.sub(r"[^a-z0-9]+", "-", url.lower().rsplit("/", 1)[-1])[:40].strip("-")
    digest = hashlib.sha1(url.encode()).hexdigest()[:10]
    return f"{stem or 'image'}-{digest}{ext}"


def download_image(url: str) -> tuple[Path, str, int]:
    """Fetch one image, verifying it really is one before it hits disk."""
    response = requests.get(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; resume-post-pipeline/1.0)"},
        timeout=30,
        allow_redirects=True,
    )
    response.raise_for_status()

    content_type = response.headers.get("content-type", "")
    if not content_type.startswith("image/"):
        raise ValueError(f"not an image ({content_type or 'unknown'}) at {url[:70]}")

    data = response.content
    if len(data) > MAX_BYTES:
        raise ValueError(f"image is {len(data) / 1048576:.1f}MB, over the 12MB limit")
    if len(data) < MIN_BYTES:
        raise ValueError("image is under 1KB — almost certainly a placeholder")

    path = config.DOWNLOAD_DIR / _safe_name(url, content_type)
    path.write_bytes(data)
    return path, content_type, len(data)


def search_and_download_image(query: str) -> dict | None:
    """Walk the candidates and return the first that actually resolves.

    None rather than an exception: no publishable photo is an ordinary outcome,
    and the orchestrator handles it by carrying on without one.
    """
    for candidate in search_images(query):
        try:
            path, content_type, size = download_image(candidate["url"])
        except Exception:
            continue
        return {
            "local_path": str(path),
            "source_url": candidate["url"],
            "description": candidate.get("description"),
            "content_type": content_type,
            "bytes": size,
        }
    return None
