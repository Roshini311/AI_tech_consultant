"""Typed HTTP REST client for querying Task 1 Knowledge Brain (never duplicates RAG)."""

import logging
from typing import Any, Optional
import httpx

from .config import get_settings

logger = logging.getLogger("task3.kb_client")


class KnowledgeBrainClient:
    """Async REST client communicating with Task 1 Knowledge Brain."""

    def __init__(self, base_url: Optional[str] = None, timeout_seconds: Optional[int] = None) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.knowledge_brain_url).rstrip("/")
        self.timeout_seconds = timeout_seconds or settings.knowledge_brain_timeout_seconds

    async def query(self, question: str, top_k: int = 4) -> dict[str, Any]:
        """Query Task 1 POST /query and gracefully return structured unavailability on error."""
        try:
            async with httpx.AsyncClient(timeout=float(self.timeout_seconds), trust_env=False) as client:
                resp = await client.post(
                    f"{self.base_url}/query",
                    json={
                        "question": question,
                        "top_k": top_k,
                        "retrieval_mode": "hybrid",
                        "auto_escalate": False,
                    },
                )
                if resp.status_code != 200:
                    return {
                        "kb_reachable": False,
                        "answer_status": "error",
                        "error": f"Knowledge Brain returned HTTP {resp.status_code}",
                        "citations": [],
                    }
                data = resp.json()
                data["kb_reachable"] = True
                return data
        except Exception as exc:
            logger.warning("Task 1 Knowledge Brain unreachable: %s", exc)
            return {
                "kb_reachable": False,
                "answer_status": "error",
                "error": str(exc),
                "citations": [],
            }
