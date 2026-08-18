"""Stage 5 — generate a NEW image using the downloaded photo as reference.

Neither source alone is good enough:

- A searched photograph is real, but it is someone else's picture. It arrives at
  the wrong aspect ratio, often carries a logo or a screenshot's worth of text,
  and its licence is only as good as the host it came from.
- A purely generated image has no such baggage but no grounding either. Asked for
  a stopwatch, the model invents one reading "71:88" with START / LAP / RESET
  burned in, because the subject is an object made of numbers.

Handing the photo BACK to the model as a reference gets both: the composition,
subject and lighting of a real scene, redrawn as an original, text-free image at
the ratio the post needs.

Two engines do the redraw. Gathos image-to-image goes first when its key is
present, because it is the tuned engine the 36 prompt styles were written
against. Gemini is behind it, and is the only engine when no i2i key is set.

That order is chosen with the sibling app's warning in mind — it records the
Gathos i2i route as "flaky across their instances" — which is exactly why
edit_image() returns None instead of raising: a flaky primary is only safe when
falling through costs nothing.
"""
from __future__ import annotations

import mimetypes
from pathlib import Path

from google import genai
from google.genai import types

import config
from services import gathos_client

# Ordered fallback: a deprecated model id must not take the feature down.
IMAGE_MODELS = (
    "gemini-3.1-flash-image",
    "gemini-3-pro-image",
    "gemini-2.5-flash-image",
)

# 4:5 is the LinkedIn-native feed ratio — it occupies the most vertical space.
DEFAULT_ASPECT = "4:5"


def _extract(response) -> tuple[bytes, str] | None:
    """Pull the first inline image out of whichever part carries it."""
    for candidate in getattr(response, "candidates", None) or []:
        content = getattr(candidate, "content", None)
        for part in (getattr(content, "parts", None) or []):
            inline = getattr(part, "inline_data", None)
            if inline is not None and getattr(inline, "data", None):
                return inline.data, getattr(inline, "mime_type", None) or "image/png"
    return None


def generate_from_reference(
    reference_path: str | Path | None,
    prompt: str,
    aspect_ratio: str = DEFAULT_ASPECT,
) -> dict:
    """Redraw `reference_path` according to `prompt`, or generate from scratch.

    Returns {"bytes", "mime_type", "model", "grounded"}. `grounded` records
    whether a reference was actually used, so the caller can tell a redrawn photo
    from an invented one when reviewing output later.
    """
    config.require("GEMINI_API_KEY")
    client = genai.Client(api_key=config.GEMINI_API_KEY)

    parts: list = []
    grounded = False
    if reference_path:
        path = Path(reference_path)
        if path.exists():
            mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
            parts.append(types.Part.from_bytes(data=path.read_bytes(), mime_type=mime))
            grounded = True

    instruction = (
        (
            "Using the reference photograph above for composition, subject and lighting, "
            "create an ORIGINAL image in that spirit. Do not copy it — reinterpret it. "
        )
        if grounded
        else ""
    ) + prompt + (
        " No text, letters, numbers, logos or watermarks anywhere in the image. "
        "Avoid subjects that are made of numbers — dashboards, stopwatches, gauges, "
        "terminals — because their readouts render as garbled digits."
    )
    parts.append(types.Part.from_text(text=instruction))

    # Gathos i2i first, but only with a reference — its whole purpose is
    # redrawing a source image, so there is nothing for it to do without one.
    if grounded and reference_path and gathos_client.is_i2i_configured():
        edited = gathos_client.edit_image(Path(reference_path).read_bytes(), instruction)
        if edited:
            return {"bytes": edited, "mime_type": "image/png",
                    "model": "gathos-i2i", "grounded": True}

    errors: list[str] = []
    for model in IMAGE_MODELS:
        try:
            response = client.models.generate_content(
                model=model,
                contents=[types.Content(role="user", parts=parts)],
                config={
                    "response_modalities": ["IMAGE"],
                    "image_config": {"aspect_ratio": aspect_ratio},
                },
            )
            found = _extract(response)
            if found:
                data, mime = found
                return {"bytes": data, "mime_type": mime, "model": model, "grounded": grounded}
            errors.append(f"{model}: no image in response")
        except Exception as err:
            errors.append(f"{model}: {err}")

    raise RuntimeError("Image generation failed. " + " | ".join(errors))
