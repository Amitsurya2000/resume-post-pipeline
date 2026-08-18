"""Stage 4 — Gemini looks at the downloaded photo AND the resume, and writes.

This is the only stage that is genuinely multi-modal, and the reason the photo is
downloaded rather than merely linked: the model is asked what is actually IN the
picture, so the caption can bridge the real scene to the candidate's work instead
of describing a scene nobody verified.

If no photo was found the stage still runs, text-only. A missing image should
cost you the visual, not the post.
"""
from __future__ import annotations

import json
import mimetypes
from pathlib import Path

from google import genai
from google.genai import types

import config


PROMPT = """You are a LinkedIn ghostwriter and art director.

You are given a candidate's parsed resume, and usually a real photograph.

Return ONLY this JSON, no prose and no code fences:
{
  "image_description": "what is literally in the photograph, one sentence (empty string if no image was supplied)",
  "image_prompt": "art direction for the final asset: how this visual should be treated to carry the post — subject, materials, lighting, mood. No text or lettering in the image. Avoid subjects made of numbers (dashboards, stopwatches, gauges): an image model renders their readouts as garbled digits.",
  "post_content": "the LinkedIn post itself, 120-220 words"
}

Rules for post_content:
- Open on a scroll-stopping first line under 12 words. It must stand alone.
- Bridge the photograph's real-world scene to the candidate's actual work.
- Every technical claim, tool and number must come from the resume. Invent nothing.
- Short paragraphs, one idea each, blank line between them.
- Close on one specific question or ask, never "let me know your thoughts".
- No hashtags inside post_content.
- Banned: passionate, seasoned, results-driven, proven track record, leveraging, thought leader.
"""


def generate_social_post(image_path: str | None, candidate_data: dict) -> dict:
    """Photo (optional) + resume JSON in, art direction + caption out."""
    config.require("GEMINI_API_KEY")
    client = genai.Client(api_key=config.GEMINI_API_KEY)

    parts: list = []
    if image_path:
        path = Path(image_path)
        mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
        parts.append(types.Part.from_bytes(data=path.read_bytes(), mime_type=mime))
        parts.append(types.Part.from_text(text="The image above is the real photograph."))

    parts.append(
        types.Part.from_text(
            text="CANDIDATE (parsed resume):\n" + json.dumps(candidate_data, indent=2)
        )
    )

    response = client.models.generate_content(
        model=config.VISION_MODEL,
        config={
            "system_instruction": PROMPT,
            "temperature": 0.9,
            "response_mime_type": "application/json",
        },
        contents=[types.Content(role="user", parts=parts)],
    )

    raw = (response.text or "").strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1].removeprefix("json").strip()
    return json.loads(raw)
