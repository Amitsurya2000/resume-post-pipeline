"""Run the v2 stage-4 prompt and render its slides through Gathos only.

Two constraints from the brief, both enforced here rather than assumed:

  - Images come from Gathos and nowhere else. image_engine falls back to Gemini
    when Gathos errors, which would quietly produce output from the wrong engine
    and make the test meaningless. This calls gathos.generate_image directly.
  - The prompt is read from prompts/stage4_v2.md rather than pasted inline, so
    what ran is the file on disk and editing it changes the next run.

Gemini still writes the copy: Gathos is text-to-image and cannot produce JSON.
"""
from __future__ import annotations

import base64
import json
import sys
import time
from pathlib import Path

import dotenv

ROOT = Path(__file__).resolve().parent
dotenv.load_dotenv(ROOT / ".env")

OUT = ROOT / "assets" / "v2-test"
SLIDES_TO_RENDER = int(sys.argv[1]) if len(sys.argv) > 1 else 3

RESUME = {
    "candidate_name": "Alex Chen",
    "industry": "Full Stack Software Engineering",
    "key_skills": ["Node.js", "Express", "React", "TypeScript", "PostgreSQL", "Redis", "AWS Lambda", "Docker"],
    "key_achievements": [
        "Cut a PostgreSQL query from 850ms to 120ms with Redis caching and targeted indexing",
        "Architected a Node.js microservice handling 1.5M daily requests, 35% throughput gain",
        "Migrated a legacy frontend to React/TypeScript, 42% faster initial page load",
        "Moved workloads to AWS Lambda, 20% lower infrastructure cost",
    ],
    "post_theme": "Slow software is a system-design problem, not a hardware problem.",
}


def log(stage: str, msg: str) -> None:
    print(f"[{stage:<10}] {msg}", flush=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    import config
    from services import gathos_client

    prompt = (ROOT / "prompts" / "stage4_v2.md").read_text(encoding="utf-8")
    log("prompt", f"stage4_v2.md, {len(prompt):,} chars")

    # -- copy ---------------------------------------------------------------
    from google import genai

    client = genai.Client(api_key=config.GEMINI_API_KEY)
    t = time.time()
    try:
        res = client.models.generate_content(
            model=config.TEXT_MODEL,
            config={
                "system_instruction": prompt,
                "temperature": 0.85,
                "response_mime_type": "application/json",
            },
            contents="PARSED RESUME JSON:\n" + json.dumps(RESUME, indent=2),
        )
    except Exception as err:
        log("copy", f"FAILED: {err}")
        return

    raw = (res.text or "").strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1].removeprefix("json").strip()
    data = json.loads(raw)
    (OUT / "v2.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    log("copy", f"{time.time() - t:.1f}s, {len(data.get('slides', []))} slides")

    # -- what the prompt asked for, checked ---------------------------------
    slides = data.get("slides") or []
    ds = data.get("design_system") or {}
    banned = ["leverage", "utilize", "delve", "unlock", "elevate", "game-changer",
              "unleash", "transformative"]
    post = data.get("post_content", "")
    hits = [b for b in banned if b in post.lower()]

    print("\n" + "=" * 78)
    print("QUALITY GATE")
    print("=" * 78)
    print(f"  slides                : {len(slides)}  (prompt demands exactly 8)")
    print(f"  hook formula          : {data.get('hook_formula')}")
    print(f"  palette               : {ds.get('palette_name')}  {ds.get('bg_hex')} / {ds.get('accent_hex')}")
    print(f"  post length           : {len(post.split())} words  (target 120-220)")
    print(f"  hashtags              : {len(data.get('hashtags') or [])}  (max 3)")
    print(f"  banned words          : {', '.join(hits) if hits else 'none'}")
    types = [s.get("slide_type") for s in slides]
    print(f"  slide types           : {' '.join(str(t) for t in types)}")
    real = [a.split()[0] for a in RESUME["key_achievements"]]
    nums = [n for n in ["850", "120", "1.5M", "35", "42", "20"] if n in json.dumps(slides)]
    print(f"  real numbers used     : {', '.join(nums) if nums else 'NONE'}")

    print("\n" + "=" * 78)
    print("POST COPY")
    print("=" * 78)
    print(post)
    print("\n" + " ".join(data.get("hashtags") or []))

    print("\n" + "=" * 78)
    print("SLIDES")
    print("=" * 78)
    for s in slides:
        print(f"\n{s.get('slide_number')}. [{s.get('slide_type')}] {s.get('headline')}")
        if s.get("body"):
            print(f"   {s['body']}")
        if s.get("badge"):
            print(f"   badge: {s['badge']}")
        print(f"   IMG: {(s.get('image_prompt') or '')[:130]}")

    # -- images: GATHOS ONLY -------------------------------------------------
    print("\n" + "=" * 78)
    print(f"GATHOS RENDER  (first {SLIDES_TO_RENDER} slides, no fallback engine)")
    print("=" * 78)
    log("gathos", f"configured: {gathos_client.is_configured()}")

    for s in slides[:SLIDES_TO_RENDER]:
        n = s.get("slide_number")
        t = time.time()
        try:
            result = gathos_client.generate_image(s.get("image_prompt", ""), width=1080, height=1350)
            dest = OUT / f"slide-{n}.png"
            saved = gathos_client.save_result(result, dest)
            if saved:
                log("gathos", f"slide {n}: {saved.name}  {saved.stat().st_size / 1024:.0f} KB  {time.time() - t:.0f}s")
            else:
                log("gathos", f"slide {n}: job finished but no image in the response")
        except Exception as err:
            log("gathos", f"slide {n}: FAILED {err}")

    print(f"\n  output: {OUT}")


if __name__ == "__main__":
    main()
