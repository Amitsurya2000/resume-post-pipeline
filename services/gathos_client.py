"""Stage 5 — hand the art direction to the external generator.

Gathos is asynchronous: a submit returns a job id and the result is polled. The
timeout here is generous on purpose — measured renders in the sibling app took
49 to 126 seconds, so anything under two minutes would abandon jobs that were
about to succeed.

Dimensions are snapped to multiples of 16 because the API rejects anything else
with a 422, and every LinkedIn-native size violates that rule.
"""
from __future__ import annotations

import base64
import time
from pathlib import Path

import requests

import config

POLL_INTERVAL = 3
POLL_TIMEOUT = 180


def _snap(value: int) -> int:
    """Round to a multiple of 16, clamped to the range the API accepts.

    Mirrors the reference implementation in the sibling TypeScript app. The
    clamp is not cosmetic: a dimension outside 512-2048 is rejected with the
    same 422 as a non-multiple, and the drift from rounding is well under 1% —
    invisible next to the crop LinkedIn applies anyway.
    """
    if value <= 0:
        value = 1024
    clamped = min(2048, max(512, round(value)))
    return min(2048, max(512, round(clamped / 16) * 16))


def is_configured() -> bool:
    return bool(config.GATHOS_API_KEY)


def generate_image(prompt: str, width: int = 1088, height: int = 1360) -> dict:
    """Submit a render, poll to completion, return the decoded result."""
    config.require("GATHOS_API_KEY")
    headers = {"Authorization": f"Bearer {config.GATHOS_API_KEY}"}

    submit = requests.post(
        f"{config.GATHOS_BASE_URL}/image-generation",
        headers=headers,
        json={"prompt": prompt, "width": _snap(width), "height": _snap(height)},
        timeout=60,
    )
    submit.raise_for_status()
    payload = submit.json()
    job_id = payload.get("job_id") or payload.get("id") or (payload.get("data") or {}).get("id")
    if not job_id:
        raise RuntimeError(f"Gathos returned no job id: {str(payload)[:200]}")

    deadline = time.time() + POLL_TIMEOUT
    while time.time() < deadline:
        poll = requests.get(
            f"{config.GATHOS_BASE_URL}/image-generation/jobs/{job_id}",
            headers=headers,
            timeout=30,
        )
        poll.raise_for_status()
        body = poll.json()
        status = (body.get("status") or (body.get("data") or {}).get("status") or "").lower()
        if status in {"completed", "succeeded", "success"}:
            return body
        if status in {"failed", "error"}:
            raise RuntimeError(f"Gathos job failed: {str(body)[:200]}")
        time.sleep(POLL_INTERVAL)

    raise TimeoutError(f"Gathos job {job_id} did not finish within {POLL_TIMEOUT}s")


def save_result(result: dict, dest: Path) -> Path | None:
    """Pull the image bytes out of whichever shape the response used."""
    def find_b64(node) -> str | None:
        if isinstance(node, str) and len(node) > 500 and not node.startswith("http"):
            return node
        if isinstance(node, dict):
            for value in node.values():
                found = find_b64(value)
                if found:
                    return found
        if isinstance(node, list):
            for value in node:
                found = find_b64(value)
                if found:
                    return found
        return None

    b64 = find_b64(result)
    if not b64:
        return None
    dest.write_bytes(base64.b64decode(b64))
    return dest

def is_i2i_configured() -> bool:
    return bool(config.GATHOS_I2I_API_KEY)


def edit_image(source_bytes: bytes, prompt: str, strength: float = 0.55) -> bytes | None:
    """Image-to-image: redraw `source_bytes` according to `prompt`.

    Returns None rather than raising when the route is unavailable or fails. The
    sibling TypeScript app records this endpoint as "flaky across their
    instances", so the caller is expected to have a second engine behind it —
    degrading to a different renderer is the designed behaviour, not an error.

    strength 0.55 keeps the reference's composition while allowing the model
    enough freedom to drop the text and branding that made the original
    unpublishable.
    """
    if not config.GATHOS_I2I_API_KEY:
        return None

    headers = {"Authorization": f"Bearer {config.GATHOS_I2I_API_KEY}"}
    payload = {
        "prompt": prompt[:2000],
        "image": "data:image/png;base64," + base64.b64encode(source_bytes).decode(),
        "strength": strength,
        "guidance_scale": 1.0,
        "steps": 8,
        "use_prompt_enhancer": True,
        "seed": -1,
    }

    try:
        submit = requests.post(
            f"{config.GATHOS_BASE_URL}/image-to-image",
            headers=headers, json=payload, timeout=60,
        )
        submit.raise_for_status()
        body = submit.json()
        job_id = body.get("job_id") or body.get("id") or (body.get("data") or {}).get("id")
        if not job_id:
            return None

        deadline = time.time() + POLL_TIMEOUT
        while time.time() < deadline:
            poll = requests.get(
                f"{config.GATHOS_BASE_URL}/image-to-image/jobs/{job_id}",
                headers=headers, timeout=30,
            )
            poll.raise_for_status()
            result = poll.json()
            status = (result.get("status") or (result.get("data") or {}).get("status") or "").lower()
            if status in {"completed", "succeeded", "success"}:
                dest_holder: list[bytes] = []

                def find(node):
                    if isinstance(node, str) and len(node) > 500 and not node.startswith("http"):
                        dest_holder.append(base64.b64decode(node))
                        return True
                    if isinstance(node, dict):
                        return any(find(v) for v in node.values())
                    if isinstance(node, list):
                        return any(find(v) for v in node)
                    return False

                find(result)
                return dest_holder[0] if dest_holder else None
            if status in {"failed", "error"}:
                return None
            time.sleep(POLL_INTERVAL)
    except Exception:
        return None
    return None

