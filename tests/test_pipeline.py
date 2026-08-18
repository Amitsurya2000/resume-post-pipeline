"""Unit tests. No network: every external call is stubbed.

The point of these is the logic AROUND the API calls — the URL filtering, the
size guards, the schema — because that is where the bugs actually were when this
pipeline was built.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import config
import database
from agents import image_searcher as imgs
from services import gathos_client as gc


# ── config ───────────────────────────────────────────────────────────────────

def test_download_dir_exists():
    assert config.DOWNLOAD_DIR.exists()


def test_require_raises_by_name():
    with pytest.raises(RuntimeError, match="NOT_A_REAL_KEY"):
        config.require("NOT_A_REAL_KEY")


# ── image filtering: the part that keeps unpublishable images out ────────────

@pytest.mark.parametrize("url", [
    "https://images.pexels.com/photos/1/x.jpg",
    "https://images.unsplash.com/photo-123",
    "https://cdn.pixabay.com/photo/2020/x.jpg",
])
def test_free_hosts_accepted(url):
    assert imgs._publishable(url)


@pytest.mark.parametrize("url", [
    "https://www.shutterstock.com/image-photo/x.jpg",       # watermarked
    "https://media.istockphoto.com/id/123/photo.jpg",       # watermarked
    "https://www.gettyimages.com/detail/photo/x",           # watermarked
    "https://web-assets.dd-static.net/bits-database.png",   # a product screenshot
    "https://squaredup.com/_next/image/?url=x",             # marketing asset
])
def test_unpublishable_rejected(url):
    assert not imgs._publishable(url)


def test_watermark_beats_free_host():
    """A watermarking library reached through a free-host URL is still rejected."""
    assert not imgs._publishable("https://images.pexels.com/redirect?to=shutterstock.com/x")


def test_safe_name_is_filesystem_safe_and_unique():
    a = imgs._safe_name("https://x.com/a b/pic?q=1&z=2", "image/png")
    b = imgs._safe_name("https://x.com/a b/pic?q=9&z=9", "image/png")
    assert a.endswith(".png") and " " not in a and "?" not in a
    assert a != b, "different URLs must not collide"


# ── gathos ───────────────────────────────────────────────────────────────────

# Values checked against the reference implementation in the TypeScript app,
# which rounds to nearest rather than up: 1350/16 = 84.375 -> 84 -> 1344.
@pytest.mark.parametrize("raw,snapped", [(1080, 1088), (1350, 1344), (1360, 1360), (627, 624)])
def test_snap_to_multiple_of_16(raw, snapped):
    assert gc._snap(raw) == snapped
    assert gc._snap(raw) % 16 == 0


@pytest.mark.parametrize("raw", [1, 0, -5, 99, 4000, 100000])
def test_snap_clamps_to_the_accepted_range(raw):
    """Out-of-range dimensions are rejected with the same 422 as a bad multiple."""
    out = gc._snap(raw)
    assert 512 <= out <= 2048 and out % 16 == 0


def test_save_result_finds_nested_base64(tmp_path: Path):
    import base64
    payload = base64.b64encode(b"\x89PNG" + b"0" * 800).decode()
    result = {"data": {"outputs": [{"image": {"b64": payload}}]}}
    dest = tmp_path / "out.png"
    assert gc.save_result(result, dest) == dest
    assert dest.read_bytes().startswith(b"\x89PNG")


def test_save_result_ignores_urls_and_short_strings(tmp_path: Path):
    assert gc.save_result({"url": "https://" + "x" * 600}, tmp_path / "o.png") is None
    assert gc.save_result({"status": "ok"}, tmp_path / "o.png") is None


# ── database ─────────────────────────────────────────────────────────────────

def test_schema_round_trip(tmp_path):
    """Runs against a throwaway database.

    This test originally called database.init_db() and wrote through the module's
    own session, which pointed at the real pipeline.db — so running the suite
    seeded three fake resumes and two fake post_outputs into production data.
    Binding a fresh engine to a temp file keeps the suite side-effect free.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", future=True)
    database.Base.metadata.create_all(engine)

    with Session(engine, future=True) as db:
        r = database.Resume(source_name="t.pdf", raw_text="x", parsed_json=json.dumps({"a": 1}))
        db.add(r); db.commit()
        img = database.SearchedImage(resume_id=r.id, search_query="q", source_url="u",
                                     local_path="p", content_type="image/png", bytes=10)
        db.add(img); db.commit()
        p = database.GeneratedPrompt(resume_id=r.id, image_id=img.id,
                                     image_prompt="ip", post_content="pc")
        db.add(p); db.commit()
        db.add(database.PostOutput(prompt_id=p.id, status="ok", asset_path="a"))
        db.commit()
        assert json.loads(r.parsed_json) == {"a": 1}
        assert img.resume.id == r.id
