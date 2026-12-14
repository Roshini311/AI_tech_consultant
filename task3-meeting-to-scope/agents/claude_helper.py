"""Shared Anthropic Claude JSON invocation helper with token & ai_mode tracking."""

import json
import logging
from typing import Any, Optional
import anthropic

from app.config import get_settings

logger = logging.getLogger("task3.agents.claude")


def extract_json_payload(raw_text: str) -> Any:
    text = raw_text.strip()
    if "```json" in text:
        text = text.split("```json", 1)[1].split("```", 1)[0].strip()
    elif "```" in text:
        text = text.split("```", 1)[1].split("```", 1)[0].strip()
    return json.loads(text)


async def call_claude_json(
    *,
    system_prompt: str,
    user_prompt: str,
    model_override: Optional[str] = None,
    max_tokens: Optional[int] = None,
) -> tuple[Optional[Any], dict[str, Any]]:
    """
    Call Claude API expecting JSON if AI_MODE is 'live'.
    Returns (parsed_json_or_None, telemetry_dict).
    """
    settings = get_settings()
    model = model_override or settings.claude_model_primary
    mode = settings.effective_ai_mode

    if mode == "mock":
        return None, {"ai_mode": "mock", "model": model, "input_tokens": 0, "output_tokens": 0}

    client = anthropic.AsyncAnthropic(
        api_key=settings.anthropic_api_key,
        timeout=float(settings.claude_timeout_seconds),
    )
    try:
        resp = await client.messages.create(
            model=model,
            max_tokens=max_tokens or settings.claude_max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        in_tok = getattr(resp.usage, "input_tokens", 0) or 0
        out_tok = getattr(resp.usage, "output_tokens", 0) or 0
        raw_text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        parsed = extract_json_payload(raw_text)
        return parsed, {
            "ai_mode": "live",
            "model": model,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
        }
    except Exception as exc:
        logger.warning("Claude call failed (%s); falling back safely: %s", model, exc)
        return None, {
            "ai_mode": "live",
            "model": model,
            "input_tokens": 0,
            "output_tokens": 0,
            "error": str(exc),
        }
