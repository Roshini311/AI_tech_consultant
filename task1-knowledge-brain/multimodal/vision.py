"""Download article screenshots and extract visible UI elements via Claude Vision."""

import base64
import io
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
import httpx
from PIL import Image
import anthropic

from app.config import get_settings
from app.database import get_connection

logger = logging.getLogger("task1.multimodal.vision")

SUPPORTED_MIME = {
    "PNG": ("image/png", ".png"),
    "JPEG": ("image/jpeg", ".jpg"),
    "WEBP": ("image/webp", ".webp"),
    "GIF": ("image/gif", ".gif"),
}


async def download_and_validate_image(
    image_url: str,
    image_id: str,
    images_dir: Path,
    client: Optional[httpx.AsyncClient] = None,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> tuple[Optional[Path], str, tuple[int, int], str]:
    """
    Download an image, validate it via Pillow, and save to local cache.
    Returns (local_path, media_type, (width, height), error_note).
    """
    images_dir.mkdir(parents=True, exist_ok=True)
    own_client = client is None
    if own_client:
        kwargs: dict[str, Any] = {"timeout": 15.0}
        if transport is not None:
            kwargs["transport"] = transport
        client = httpx.AsyncClient(**kwargs)

    try:
        resp = await client.get(image_url, follow_redirects=True)
        resp.raise_for_status()
        raw_bytes = resp.content
        if len(raw_bytes) > 10 * 1024 * 1024:
            return None, "", (0, 0), "Image exceeds 10MB safety limit"

        with Image.open(io.BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            if fmt not in SUPPORTED_MIME:
                return None, "", (0, 0), f"Unsupported image format: {fmt or 'unknown'}"
            width, height = img.size
            media_type, ext = SUPPORTED_MIME[fmt]

        out_path = images_dir / f"{image_id}{ext}"
        out_path.write_bytes(raw_bytes)
        return out_path, media_type, (width, height), ""
    except Exception as exc:
        logger.warning("Failed downloading image %s: %s", image_url, exc)
        return None, "", (0, 0), f"Download/validation failed: {exc}"
    finally:
        if own_client and client is not None:
            await client.aclose()


def _parse_vision_json(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if "```json" in text:
        text = text.split("```json", 1)[1].split("```", 1)[0].strip()
    elif "```" in text:
        text = text.split("```", 1)[1].split("```", 1)[0].strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {
        "vision_description": raw_text.strip()[:800],
        "extracted_ui_labels": [],
        "uncertainty_note": "Model response was unstructured; manual inspection recommended.",
    }


async def analyze_screenshot(
    *,
    image_path: Optional[Path],
    media_type: str,
    dimensions: tuple[int, int],
    article_title: str,
    section_heading: str,
    alt_text: str,
    nearby_text: str,
    download_error: str = "",
) -> dict[str, Any]:
    """
    Analyze a screenshot using Claude Vision (live mode) or deterministic metadata fallback (mock mode).
    Never invents visible UI text that wasn't observed.
    """
    settings = get_settings()

    if download_error or image_path is None or not image_path.exists():
        return {
            "vision_description": (
                f"Screenshot could not be downloaded ({download_error or 'missing file'}). "
                f"Surrounding article context ({section_heading}): {nearby_text[:250]}"
            ).strip(),
            "extracted_ui_labels": [],
            "uncertainty_note": download_error or "Image unavailable for visual inspection.",
            "vision_model": settings.claude_model_vision,
            "ai_mode": settings.effective_ai_mode,
        }

    width, height = dimensions
    low_res_note = ""
    if width < 80 or height < 80:
        low_res_note = f"Low resolution image ({width}x{height}px); likely an icon or unclear thumbnail."

    if settings.effective_ai_mode == "mock":
        # Clearly marked mock/development mode — never claim Claude Vision read pixels
        desc_parts = [
            f"[Mock Vision Mode] Local image verified ({width}x{height}px, {media_type}) for article '{article_title}', section '{section_heading}'."
        ]
        if alt_text:
            desc_parts.append(f"HTML alt description: {alt_text}.")
        if nearby_text:
            desc_parts.append(f"Associated documentation text: {nearby_text[:300]}.")
        return {
            "vision_description": " ".join(desc_parts),
            "extracted_ui_labels": [],
            "uncertainty_note": low_res_note
            or "Running in mock AI mode (no ANTHROPIC_API_KEY); pixel-level UI label extraction requires live Claude Vision.",
            "vision_model": settings.claude_model_vision,
            "ai_mode": "mock",
        }

    # Live Claude Vision call
    img_b64 = base64.standard_b64encode(image_path.read_bytes()).decode("ascii")
    prompt = (
        "You are inspecting a product documentation screenshot.\n"
        f"Article Title: {article_title}\n"
        f"Section Heading: {section_heading}\n"
        f"HTML Alt Text: {alt_text or '(none)'}\n"
        f"Nearby Text: {nearby_text[:500] or '(none)'}\n\n"
        "Strict rules:\n"
        "1. Describe ONLY interface elements, labels, buttons, menu paths, toggles, and settings visibly shown in the image.\n"
        "2. Do NOT invent or guess text that is blurry, cropped, or not visible.\n"
        "3. If the screenshot is unclear or unreadable, explicitly state that in uncertainty_note.\n"
        "Return strict JSON with keys:\n"
        '  "vision_description": string,\n'
        '  "extracted_ui_labels": list of strings,\n'
        '  "uncertainty_note": string (empty if clear)'
    )

    client = anthropic.AsyncAnthropic(
        api_key=settings.anthropic_api_key,
        timeout=float(settings.claude_timeout_seconds),
    )
    try:
        resp = await client.messages.create(
            model=settings.claude_model_vision,
            max_tokens=700,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": media_type,
                                "data": img_b64,
                            },
                        },
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        )
        raw_text = "".join(
            block.text for block in resp.content if getattr(block, "type", "") == "text"
        )
        parsed = _parse_vision_json(raw_text)
        uncertainty = str(parsed.get("uncertainty_note") or "")
        if low_res_note and low_res_note not in uncertainty:
            uncertainty = f"{low_res_note} {uncertainty}".strip()
        return {
            "vision_description": str(parsed.get("vision_description") or ""),
            "extracted_ui_labels": [str(x) for x in (parsed.get("extracted_ui_labels") or [])],
            "uncertainty_note": uncertainty,
            "vision_model": settings.claude_model_vision,
            "ai_mode": "live",
        }
    except Exception as exc:
        logger.error("Claude Vision call failed for %s: %s", image_path, exc)
        return {
            "vision_description": f"Vision call failed ({exc}). Nearby text: {nearby_text[:250]}",
            "extracted_ui_labels": [],
            "uncertainty_note": f"Claude Vision API error: {exc}",
            "vision_model": settings.claude_model_vision,
            "ai_mode": "live",
        }


async def process_article_images(
    article: dict[str, Any],
    *,
    db_path: Optional[str] = None,
    images_dir: Optional[Path] = None,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    max_images_per_article: int = 8,
) -> list[dict[str, Any]]:
    """Download, analyze, and persist all relevant screenshots for a parsed article."""
    settings = get_settings()
    target_dir = images_dir or settings.resolve_path(settings.task1_images_dir)
    images = article.get("images") or []
    if not images:
        return []

    conn = get_connection(db_path)
    processed: list[dict[str, Any]] = []
    now_iso = datetime.now(timezone.utc).isoformat()

    try:
        # Clear old image records for this article before re-populating
        conn.execute("DELETE FROM article_images WHERE article_id = ?", (article["article_id"],))

        kwargs: dict[str, Any] = {"timeout": 15.0}
        if transport is not None:
            kwargs["transport"] = transport

        async with httpx.AsyncClient(**kwargs) as client:
            for img in images[:max_images_per_article]:
                local_path, media_type, dims, err = await download_and_validate_image(
                    img["image_url"],
                    img["image_id"],
                    target_dir,
                    client=client,
                )
                analysis = await analyze_screenshot(
                    image_path=local_path,
                    media_type=media_type,
                    dimensions=dims,
                    article_title=article["title"],
                    section_heading=img.get("section_heading", ""),
                    alt_text=img.get("alt_text", ""),
                    nearby_text=img.get("nearby_text", ""),
                    download_error=err,
                )
                record = {
                    "id": img["image_id"],
                    "article_id": article["article_id"],
                    "image_url": img["image_url"],
                    "local_path": str(local_path) if local_path else "",
                    "alt_text": img.get("alt_text", ""),
                    "nearby_text": img.get("nearby_text", ""),
                    "section_heading": img.get("section_heading", ""),
                    **analysis,
                    "processed_at": now_iso,
                }
                conn.execute(
                    """
                    INSERT INTO article_images
                    (id, article_id, image_url, local_path, alt_text, nearby_text, section_heading,
                     vision_description, extracted_ui_labels, uncertainty_note, vision_model, ai_mode, processed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record["id"],
                        record["article_id"],
                        record["image_url"],
                        record["local_path"],
                        record["alt_text"],
                        record["nearby_text"],
                        record["section_heading"],
                        record["vision_description"],
                        json.dumps(record["extracted_ui_labels"]),
                        record["uncertainty_note"],
                        record["vision_model"],
                        record["ai_mode"],
                        record["processed_at"],
                    ),
                )
                processed.append(record)
        conn.commit()
    finally:
        conn.close()

    return processed
