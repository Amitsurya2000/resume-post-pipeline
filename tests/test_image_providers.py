"""Provider-chain tests. No network: requests is stubbed throughout.

What is worth testing here is the ORDER and the DEGRADATION, because that is the
whole point of the chain: a missing key must be skipped silently, a failing
provider must fall through rather than raise, and the watermark blocklist must
survive both paths.
"""
from __future__ import annotations

import pytest

import config
from agents import image_searcher as imgs


class FakeResponse:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


PEXELS_PAYLOAD = {
    "photos": [
        {"src": {"large": "https://images.pexels.com/photos/1/a.jpg", "tiny": "x"},
         "alt": "an engineer at a desk", "photographer": "Ada L"},
        {"src": {"large": "https://images.pexels.com/photos/2/b.jpg"}, "alt": None},
        {"src": {}},                       # no large -> skipped
    ]
}

UNSPLASH_PAYLOAD = {
    "results": [
        {"urls": {"regular": "https://images.unsplash.com/photo-1", "thumb": "x"},
         "alt_description": "server racks", "user": {"name": "Grace H"}},
        {"urls": {}},                      # no regular -> skipped
    ]
}


# ── parsers ──────────────────────────────────────────────────────────────────

def test_pexels_parses_src_large(monkeypatch):
    monkeypatch.setattr(config, "PEXELS_API_KEY", "k")
    monkeypatch.setattr(imgs.requests, "get", lambda *a, **k: FakeResponse(PEXELS_PAYLOAD))
    out = imgs._search_pexels("q", 8)
    assert [p["url"] for p in out] == [
        "https://images.pexels.com/photos/1/a.jpg",
        "https://images.pexels.com/photos/2/b.jpg",
    ]
    assert out[0]["provider"] == "pexels" and out[0]["credit"] == "Ada L"
    assert out[0]["description"] == "an engineer at a desk"


def test_unsplash_parses_urls_regular(monkeypatch):
    monkeypatch.setattr(config, "UNSPLASH_API_KEY", "k")
    monkeypatch.setattr(imgs.requests, "get", lambda *a, **k: FakeResponse(UNSPLASH_PAYLOAD))
    out = imgs._search_unsplash("q", 8)
    assert [p["url"] for p in out] == ["https://images.unsplash.com/photo-1"]
    assert out[0]["provider"] == "unsplash" and out[0]["credit"] == "Grace H"


def test_unsplash_sends_client_id_header(monkeypatch):
    seen = {}
    monkeypatch.setattr(config, "UNSPLASH_API_KEY", "abc123")

    def fake_get(url, headers=None, params=None, timeout=None):
        seen.update(headers or {})
        return FakeResponse(UNSPLASH_PAYLOAD)

    monkeypatch.setattr(imgs.requests, "get", fake_get)
    imgs._search_unsplash("q", 8)
    assert seen["Authorization"] == "Client-ID abc123"


# ── chain order and degradation ──────────────────────────────────────────────

def test_pexels_wins_when_configured(monkeypatch):
    monkeypatch.setattr(config, "PEXELS_API_KEY", "k")
    monkeypatch.setattr(config, "UNSPLASH_API_KEY", "k")
    monkeypatch.setattr(config, "TAVILY_API_KEY", "k")
    monkeypatch.setattr(imgs, "_search_pexels", lambda q, n: [{"url": "https://images.pexels.com/p.jpg"}])
    monkeypatch.setattr(imgs, "_search_unsplash", lambda q, n: pytest.fail("unsplash must not run"))
    monkeypatch.setattr(imgs, "_search_tavily", lambda q, n: pytest.fail("tavily must not run"))
    assert imgs.search_images("q")[0]["url"].endswith("p.jpg")


def test_missing_key_is_skipped_not_attempted(monkeypatch):
    monkeypatch.setattr(config, "PEXELS_API_KEY", "")
    monkeypatch.setattr(config, "UNSPLASH_API_KEY", "k")
    monkeypatch.setattr(config, "TAVILY_API_KEY", "k")
    monkeypatch.setattr(imgs, "_search_pexels", lambda q, n: pytest.fail("no key: must be skipped"))
    monkeypatch.setattr(imgs, "_search_unsplash", lambda q, n: [{"url": "https://images.unsplash.com/u"}])
    assert imgs.search_images("q")[0]["url"].endswith("/u")


def test_failing_provider_falls_through(monkeypatch):
    monkeypatch.setattr(config, "PEXELS_API_KEY", "k")
    monkeypatch.setattr(config, "UNSPLASH_API_KEY", "")
    monkeypatch.setattr(config, "TAVILY_API_KEY", "k")

    def boom(q, n):
        raise RuntimeError("429 rate limited")

    monkeypatch.setattr(imgs, "_search_pexels", boom)
    monkeypatch.setattr(imgs, "_search_tavily", lambda q, n: [{"url": "https://images.pexels.com/t"}])
    assert imgs.search_images("q")[0]["url"].endswith("/t")


def test_empty_provider_falls_through(monkeypatch):
    """No results is not an error, but it must still advance the chain."""
    monkeypatch.setattr(config, "PEXELS_API_KEY", "k")
    monkeypatch.setattr(config, "UNSPLASH_API_KEY", "")
    monkeypatch.setattr(config, "TAVILY_API_KEY", "k")
    monkeypatch.setattr(imgs, "_search_pexels", lambda q, n: [])
    monkeypatch.setattr(imgs, "_search_tavily", lambda q, n: [{"url": "https://images.unsplash.com/t"}])
    assert len(imgs.search_images("q")) == 1


def test_no_keys_returns_empty_not_error(monkeypatch):
    for name in ("PEXELS_API_KEY", "UNSPLASH_API_KEY", "TAVILY_API_KEY"):
        monkeypatch.setattr(config, name, "")
    assert imgs.search_images("q") == []


# ── the blocklist survives the provider path ─────────────────────────────────

def test_watermarked_rejected_even_from_a_provider(monkeypatch):
    monkeypatch.setattr(config, "PEXELS_API_KEY", "k")
    monkeypatch.setattr(config, "UNSPLASH_API_KEY", "")
    monkeypatch.setattr(config, "TAVILY_API_KEY", "")
    monkeypatch.setattr(imgs, "_search_pexels", lambda q, n: [
        {"url": "https://cdn.shutterstock.com/via-provider.jpg"},
        {"url": "https://images.pexels.com/ok.jpg"},
    ])
    urls = [p["url"] for p in imgs.search_images("q")]
    assert urls == ["https://images.pexels.com/ok.jpg"]


def test_provider_urls_bypass_the_host_allowlist(monkeypatch):
    """A provider serving from an unlisted CDN must not be silently dropped."""
    monkeypatch.setattr(config, "PEXELS_API_KEY", "k")
    monkeypatch.setattr(config, "UNSPLASH_API_KEY", "")
    monkeypatch.setattr(config, "TAVILY_API_KEY", "")
    odd = "https://some-new-cdn.pexelscdn.io/photo.jpg"
    assert not imgs._publishable(odd), "precondition: not on the allowlist"
    monkeypatch.setattr(imgs, "_search_pexels", lambda q, n: [{"url": odd}])
    assert [p["url"] for p in imgs.search_images("q")] == [odd]


def test_limit_is_respected(monkeypatch):
    monkeypatch.setattr(config, "PEXELS_API_KEY", "k")
    monkeypatch.setattr(imgs, "_search_pexels",
                        lambda q, n: [{"url": f"https://images.pexels.com/{i}.jpg"} for i in range(20)])
    assert len(imgs.search_images("q", limit=3)) == 3


# ── config ───────────────────────────────────────────────────────────────────

def test_optional_keys_never_reported_as_missing(monkeypatch):
    monkeypatch.setattr(config, "PEXELS_API_KEY", "")
    monkeypatch.setattr(config, "UNSPLASH_API_KEY", "")
    assert "PEXELS_API_KEY" not in config.missing_keys()
    assert "UNSPLASH_API_KEY" not in config.missing_keys()


def test_photo_providers_reports_in_priority_order(monkeypatch):
    monkeypatch.setattr(config, "PEXELS_API_KEY", "k")
    monkeypatch.setattr(config, "UNSPLASH_API_KEY", "k")
    assert config.photo_providers() == ["pexels", "unsplash"]
