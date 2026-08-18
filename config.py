"""Environment and paths, loaded once and validated at import.

Keys are read from .env rather than the shell so the pipeline behaves the same
whether it is run from a terminal, a cron job or a test. Missing keys are
reported by name at startup rather than surfacing later as a 401 from whichever
service happened to be called first.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
TAVILY_API_KEY: str = os.getenv("TAVILY_API_KEY", "")
GATHOS_API_KEY: str = os.getenv("GATHOS_IMAGE_API_KEY", "")
# Separate key: Gathos bills text-to-image and image-to-image independently.
GATHOS_I2I_API_KEY: str = os.getenv("GATHOS_I2I_API_KEY", "")
GATHOS_BASE_URL: str = os.getenv("GATHOS_BASE_URL", "https://gathos.com/api/v1")
DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///pipeline.db")

# Stock-photo providers, both OPTIONAL and both absent by default.
#
# They exist because Tavily is a general web search wearing an image-search hat:
# measured on six generic queries it returned a publishable photo twice. These
# two return licensed photography by definition, so when either key is present
# the reference-grounded path fires almost every time instead of two in six.
#
# Deliberately not in missing_keys(): that reports keys whose absence breaks the
# pipeline, and these degrade to Tavily rather than breaking anything.
PEXELS_API_KEY: str = os.getenv("PEXELS_API_KEY", "")
UNSPLASH_API_KEY: str = os.getenv("UNSPLASH_API_KEY", "")

DOWNLOAD_DIR: Path = ROOT / "assets" / "downloads"
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

# gemini-3.6-flash is what the sibling TypeScript app uses; keeping the same
# model means output from the two pipelines is comparable.
TEXT_MODEL = "gemini-3.6-flash"
VISION_MODEL = "gemini-3.6-flash"


def photo_providers() -> list[str]:
    """Which optional photo providers are configured, in priority order."""
    return [
        name
        for name, value in (("pexels", PEXELS_API_KEY), ("unsplash", UNSPLASH_API_KEY))
        if value
    ]


def missing_keys() -> list[str]:
    """Names of the REQUIRED keys that are absent. Empty means fully configured."""
    return [
        name
        for name, value in (
            ("GEMINI_API_KEY", GEMINI_API_KEY),
            ("TAVILY_API_KEY", TAVILY_API_KEY),
            ("GATHOS_IMAGE_API_KEY", GATHOS_API_KEY),
        )
        if not value
    ]


def require(*names: str) -> None:
    """Fail loudly, and by name, before a request is built."""
    absent = [n for n in names if not globals().get(n)]
    if absent:
        raise RuntimeError(
            f"Missing required key(s): {', '.join(absent)}. Add them to {ROOT / '.env'}"
        )
