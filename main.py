"""Orchestrator: resume in, LinkedIn post out.

    python main.py <resume.pdf|resume.txt|"raw text">  [--render]

Every stage writes its row before the next begins, so a run that dies at stage 4
still leaves the parsed resume and the downloaded image in the database. Stages 2
and 5 are allowed to fail without ending the run — an image is an enhancement,
and the post is the deliverable.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import config
import database
from agents.image_generator import generate_from_reference
from agents.image_searcher import search_and_download_image
from agents.post_generator import generate_social_post
from agents.resume_parser import load_resume_text, parse_resume
from services import gathos_client


def log(stage: str, message: str) -> None:
    print(f"[{stage:<12}] {message}", flush=True)


def run(source: str, render: bool = False) -> dict:
    started = time.time()
    database.init_db()

    absent = config.missing_keys()
    if absent:
        log("config", f"WARNING missing: {', '.join(absent)}")

    # ── 1. resume ────────────────────────────────────────────────────────────
    log("1/5 resume", f"reading {source[:60]}")
    text = load_resume_text(source)
    if not text.strip():
        raise SystemExit("Resume is empty — nothing to parse.")
    log("1/5 resume", f"{len(text):,} chars -> Gemini")

    t = time.time()
    parsed = parse_resume(text)
    log("1/5 resume", f"parsed in {time.time() - t:.1f}s")
    log("1/5 resume", f"industry: {parsed.get('industry')}")
    log("1/5 resume", f"query   : {parsed.get('visual_search_keywords')}")

    with database.session() as db:
        resume_row = database.Resume(
            source_name=Path(source).name if Path(source).exists() else "inline-text",
            raw_text=text[:200000],
            parsed_json=json.dumps(parsed, ensure_ascii=False),
        )
        db.add(resume_row)
        db.commit()
        resume_id = resume_row.id
    log("1/5 resume", f"stored as resume #{resume_id}")

    # ── 2. image ─────────────────────────────────────────────────────────────
    image = None
    image_id = None
    query = parsed.get("visual_search_keywords", "")
    try:
        log("2/5 image", f"searching: {query[:60]}")
        t = time.time()
        image = search_and_download_image(query)
        if image:
            log("2/5 image", f"downloaded {Path(image['local_path']).name} "
                            f"({image['bytes'] / 1024:.0f} KB) in {time.time() - t:.1f}s")
        else:
            log("2/5 image", "no publishable photo found — continuing without one")
    except Exception as err:  # a missing image must not end the run
        log("2/5 image", f"FAILED ({err}) — continuing without one")

    if image:
        with database.session() as db:
            row = database.SearchedImage(
                resume_id=resume_id, search_query=query,
                source_url=image["source_url"], local_path=image["local_path"],
                content_type=image["content_type"], bytes=image["bytes"],
            )
            db.add(row)
            db.commit()
            image_id = row.id
        log("2/5 image", f"stored as image #{image_id}")

    # ── 3+4. multi-modal generation ──────────────────────────────────────────
    log("3/5 write", "resume + photo -> Gemini (multi-modal)")
    t = time.time()
    result = generate_social_post(image["local_path"] if image else None, parsed)
    log("3/5 write", f"written in {time.time() - t:.1f}s, "
                     f"{len(result.get('post_content', ''))} chars")

    with database.session() as db:
        prompt_row = database.GeneratedPrompt(
            resume_id=resume_id, image_id=image_id,
            image_prompt=result.get("image_prompt", ""),
            post_content=result.get("post_content", ""),
        )
        db.add(prompt_row)
        db.commit()
        prompt_id = prompt_row.id
    log("4/5 store", f"stored as prompt #{prompt_id}")

    # ── 5. render the final asset ────────────────────────────────────────────
    #
    # The downloaded photo is passed back in as a REFERENCE rather than published
    # directly. That keeps the composition and lighting of a real scene while
    # producing an original, text-free image at the ratio the post needs — and it
    # sidesteps the licence question that publishing a searched photo would raise.
    if render:
        reference = image["local_path"] if image else None
        log("5/5 render", "redrawing from the downloaded photo"
                          if reference else "no reference — generating from the prompt alone")
        t = time.time()
        status, asset, error, response = "failed", None, None, {}
        try:
            art = generate_from_reference(reference, result.get("image_prompt", ""))
            dest = config.DOWNLOAD_DIR / f"generated-{prompt_id}.png"
            dest.write_bytes(art["bytes"])
            asset, status = str(dest), "ok"
            response = {"model": art["model"], "grounded": art["grounded"],
                        "bytes": len(art["bytes"])}
            log("5/5 render", f"saved {dest.name} ({len(art['bytes']) / 1024:.0f} KB) "
                              f"via {art['model']} in {time.time() - t:.1f}s"
                              f"{' [grounded in the photo]' if art['grounded'] else ''}")
        except Exception as err:
            error = str(err)
            log("5/5 render", f"FAILED: {err}")
        with database.session() as db:
            db.add(database.PostOutput(
                prompt_id=prompt_id, status=status, asset_path=asset,
                response_json=json.dumps(response)[:20000], error=error,
            ))
            db.commit()
    else:
        log("5/5 render", "skipped (pass --render to enable)")

    log("done", f"{time.time() - started:.1f}s total")
    return {"resume_id": resume_id, "image_id": image_id, "prompt_id": prompt_id, **result}


def main() -> None:
    parser = argparse.ArgumentParser(description="Resume -> LinkedIn post pipeline")
    parser.add_argument("resume", help="path to a PDF/txt resume, or the text itself")
    parser.add_argument("--render", action="store_true", help="also generate the image via Gathos")
    args = parser.parse_args()

    out = run(args.resume, render=args.render)

    print("\n" + "=" * 76)
    print("POST")
    print("=" * 76)
    print(out.get("post_content", ""))
    print("\n" + "-" * 76)
    print("ART DIRECTION")
    print("-" * 76)
    print(out.get("image_prompt", ""))
    if out.get("image_description"):
        print(f"\nphoto shows: {out['image_description']}")


if __name__ == "__main__":
    sys.exit(main())
