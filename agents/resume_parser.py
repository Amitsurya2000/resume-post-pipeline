"""Stage 1 — Gemini reads the resume and returns structured JSON.

The search query is the field that earns this stage its keep. Everything else
here could be regex'd out of a CV badly; a query like "financial auditor
reviewing inventory inside a car dealership" requires understanding what the
person's work LOOKS like, which is the one thing a model is better at than a
parser.
"""
from __future__ import annotations

import json
from pathlib import Path

from google import genai

import config


PROMPT = """You are a technical recruiter and personal-branding strategist.

Read the resume and return ONLY this JSON, no prose and no code fences:
{
  "candidate_name": "",
  "industry": "their domain or niche, e.g. Financial Auditing, Computer Vision",
  "key_skills": ["5-8 specific technologies, tools or methods NAMED IN THE RESUME"],
  "key_achievements": ["3-5 real accomplishments, each with its number if the resume gives one"],
  "post_theme": "one sentence: the single most postworthy story in this resume",
  "visual_search_keywords": "6-12 plain words describing a REAL SCENE that could be photographed, matching this person's daily work. Something a camera could capture: 'auditor reviewing inventory in a car dealership showroom', 'engineer checking server racks in a data centre'. No abstractions, no style words, no lighting notes."
}

Rules:
- Never invent a skill, employer, number or achievement that is not in the resume.
- visual_search_keywords must describe a scene that exists, not a concept.
"""


def _read_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def load_resume_text(source: str | Path) -> str:
    """Accept a PDF path, a text-file path, or the resume text itself."""
    path = Path(source)
    if path.exists() and path.suffix.lower() == ".pdf":
        return _read_pdf(path)
    if path.exists():
        return path.read_text(encoding="utf-8", errors="ignore")
    return str(source)


def parse_resume(resume_text: str) -> dict:
    """Resume text in, structured dict out. Raises on an unparseable response."""
    config.require("GEMINI_API_KEY")
    client = genai.Client(api_key=config.GEMINI_API_KEY)

    response = client.models.generate_content(
        model=config.TEXT_MODEL,
        config={
            "system_instruction": PROMPT,
            "temperature": 0.3,
            "response_mime_type": "application/json",
        },
        contents=resume_text[:30000],
    )

    raw = (response.text or "").strip()
    # Some responses still arrive fenced despite the mime type.
    if raw.startswith("```"):
        raw = raw.split("```")[1].removeprefix("json").strip()

    data = json.loads(raw)
    if not data.get("visual_search_keywords"):
        raise ValueError("Gemini returned no visual_search_keywords")
    return data
