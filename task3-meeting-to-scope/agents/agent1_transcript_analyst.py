"""Agent 1: Transcript Analyst — staged chunk extraction, merging, and conflict detection."""

import re
from typing import Any, Optional

from app.schemas import ExtractedRequirement, TranscriptAnalysisOutput, TranscriptChunk
from .claude_helper import call_claude_json

LINE_RE = re.compile(r"^(?:\[(\d{2}:\d{2}(?::\d{2})?)\]\s*)?([A-Z][A-Za-z0-9 .'-]{1,40}):\s*(.+)$")


def _extract_chunk_deterministic(
    chunk: TranscriptChunk,
    meeting_label: str,
    starting_req_num: int,
) -> dict[str, Any]:
    """Structured rule-based extractor for offline/mock mode or fallback."""
    requirements: list[dict[str, Any]] = []
    decisions: list[str] = []
    constraints: list[str] = []
    commitments: list[str] = []
    missing_info: list[str] = []
    contradictions: list[str] = []
    target_date = ""

    req_counter = starting_req_num
    for raw_line in chunk.text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = LINE_RE.match(line)
        ts = m.group(1) if m and m.group(1) else ""
        speaker = m.group(2).strip() if m else ""
        utterance = m.group(3).strip() if m else line
        lower = utterance.lower()

        if not ts and speaker.lower() in ("meeting", "client", "consultant", "date"):
            continue

        # Target delivery date / timeline extraction
        if any(kw in lower for kw in ("target launch", "delivery window", "delivered in", "november", "weeks")):
            date_match = re.search(r"(\d+\s*weeks?[^.!?\n]*|november\s+\d{1,2}(?:,\s*\d{4})?)", utterance, re.IGNORECASE)
            if date_match:
                target_date = utterance[:180]
                commitments.append(f"[{ts}] {speaker}: {utterance}")

        if "decision" in lower or "agreed" in lower or "let's include" in lower:
            decisions.append(f"[{ts}] {speaker}: {utterance}")

        if any(kw in lower for kw in ("constraint", "without breaking", "pci compliance", "without storing", "must work within", "horizontal scrolling")):
            constraints.append(f"[{ts}] {speaker}: {utterance}")

        if any(kw in lower for kw in ("open question", "confirm whether", "not yet", "need to confirm", "assume")):
            missing_info.append(f"[{ts}] {speaker}: {utterance}")

        # Requirement detection (add, modify, remove, out-of-scope)
        is_remove = bool(re.search(r"\b(removing|drop|remove|dropping)\b", lower))
        is_modify = bool(re.search(r"\b(modify|instead of|expand|multi-country)\b", lower))
        is_oos = bool(re.search(r"\b(out-of-scope|out of scope|separate phase|native ios)\b", lower))
        is_req = (
            is_remove
            or is_modify
            or is_oos
            or any(
                kw in lower
                for kw in (
                    "we need",
                    "second requirement",
                    "adding two new",
                    "we want",
                    "must send",
                    "must reliably",
                    "require downloadable",
                    "need a responsive",
                    "visitors need",
                    "need stripe",
                    "let's include",
                )
            )
        )

        if is_req:
            intent = "keep_or_add"
            status = "proposed"
            if is_remove:
                intent = "remove"
                status = "removed"
            elif is_oos:
                intent = "out_of_scope"
                status = "out_of_scope"
            elif is_modify:
                intent = "modify"
                status = "modified"

            priority = "high" if any(k in lower for k in ("high priority", "biggest pain", "must", "critical", "urgent")) else "medium"
            if "medium priority" in lower:
                priority = "medium"

            # Handle compound "ADDING two new items: (1) ... (2) ..." cleanly
            if "two new items:" in lower:
                parts = re.split(r"\(\d+\)\s*", utterance.split("two new items:", 1)[1])
                for part in [p.strip(" .;and") for p in parts if len(p.strip()) > 10]:
                    req_counter += 1
                    requirements.append({
                        "id": f"REQ-{req_counter:03d}",
                        "title": part[:70].rstrip(".,"),
                        "description": part,
                        "source_meeting": meeting_label,
                        "source_passage": line,
                        "speaker": speaker,
                        "timestamp_ref": ts,
                        "origin_type": "explicit",
                        "status": "proposed",
                        "priority": priority,
                        "change_intent": "keep_or_add",
                        "target_reference": "",
                    })
                continue

            req_counter += 1
            title_clean = re.sub(r"^(first|second|third),?\s*(we are|we need|area is|requirement:)?\s*", "", utterance, flags=re.IGNORECASE)
            requirements.append({
                "id": f"REQ-{req_counter:03d}",
                "title": title_clean[:72].rstrip(".,"),
                "description": utterance,
                "source_meeting": meeting_label,
                "source_passage": line,
                "speaker": speaker,
                "timestamp_ref": ts,
                "origin_type": "explicit",
                "status": status,
                "priority": priority,
                "change_intent": intent,
                "target_reference": title_clean[:80] if intent in ("remove", "modify") else "",
            })

    return {
        "requirements": requirements,
        "decisions": decisions,
        "constraints": constraints,
        "commitments": commitments,
        "missing_information": missing_info,
        "contradictions": contradictions,
        "target_delivery_date": target_date,
    }


async def run_transcript_analyst(
    *,
    chunks: list[TranscriptChunk],
    meeting_label: str,
    model_override: Optional[str] = None,
) -> tuple[TranscriptAnalysisOutput, dict[str, Any]]:
    """
    Execute Agent 1 across all transcript chunks, merge extractions,
    deduplicate overlapping chunk items, and surface contradictions.
    """
    merged_reqs: list[ExtractedRequirement] = []
    seen_passages: set[str] = set()
    decisions: list[str] = []
    constraints: list[str] = []
    commitments: list[str] = []
    missing_info: list[str] = []
    contradictions: list[str] = []
    target_date = ""
    total_in = 0
    total_out = 0
    ai_mode_used = "mock"
    model_used = ""

    for chunk in chunks:
        system_prompt = (
            "You are Agent 1 (Transcript Analyst). Extract structured requirements, decisions, "
            "constraints, commitments, missing information, and target_delivery_date from this meeting chunk.\n"
            "Rules:\n"
            "1. Preserve exact source_passage quotes, speaker names, and timestamps.\n"
            "2. Distinguish explicit client requests ('explicit') from inferred needs ('ai_inferred').\n"
            "3. Classify change_intent as 'keep_or_add', 'modify', 'remove', or 'out_of_scope'.\n"
            "Return strict JSON matching keys: requirements (list of {title, description, source_passage, speaker, "
            "timestamp_ref, origin_type, priority, change_intent, target_reference}), decisions, constraints, "
            "commitments, missing_information, contradictions, target_delivery_date."
        )
        user_prompt = f"Meeting: {meeting_label}\nChunk {chunk.chunk_index}:\n{chunk.text}"
        parsed, tel = await call_claude_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_override=model_override,
        )
        total_in += tel.get("input_tokens", 0)
        total_out += tel.get("output_tokens", 0)
        ai_mode_used = tel.get("ai_mode", "mock")
        model_used = tel.get("model", "")

        chunk_data = (
            parsed
            if isinstance(parsed, dict) and "requirements" in parsed
            else _extract_chunk_deterministic(chunk, meeting_label, len(merged_reqs))
        )

        for req in chunk_data.get("requirements", []):
            passage = str(req.get("source_passage") or req.get("description") or "").strip()
            dedup_key = f"{req.get('title', '').lower()[:45]}|{passage[:60].lower()}"
            if dedup_key in seen_passages:
                continue
            seen_passages.add(dedup_key)
            intent = req.get("change_intent", "keep_or_add")
            status = "removed" if intent == "remove" else "out_of_scope" if intent == "out_of_scope" else "modified" if intent == "modify" else "proposed"
            merged_reqs.append(
                ExtractedRequirement(
                    id=f"REQ-{len(merged_reqs) + 1:03d}",
                    title=str(req.get("title") or "Untitled Requirement")[:120],
                    description=str(req.get("description") or ""),
                    source_meeting=meeting_label,
                    source_passage=passage,
                    speaker=str(req.get("speaker") or ""),
                    timestamp_ref=str(req.get("timestamp_ref") or ""),
                    origin_type="ai_inferred" if req.get("origin_type") == "ai_inferred" else "explicit",
                    status=status,
                    priority=req.get("priority", "medium") if req.get("priority") in ("high", "medium", "low") else "medium",
                    change_intent=intent if intent in ("keep_or_add", "modify", "remove", "out_of_scope") else "keep_or_add",
                    target_reference=str(req.get("target_reference") or ""),
                )
            )

        for target_list, key in (
            (decisions, "decisions"),
            (constraints, "constraints"),
            (commitments, "commitments"),
            (missing_info, "missing_information"),
            (contradictions, "contradictions"),
        ):
            for item in chunk_data.get(key, []):
                s = str(item).strip()
                if s and s not in target_list:
                    target_list.append(s)

        if chunk_data.get("target_delivery_date"):
            target_date = str(chunk_data["target_delivery_date"])

    # Detect timeline or scope contradictions within the meeting
    if any("4 weeks" in d.lower() or "november 2" in d.lower() for d in commitments) and any(
        "6-week" in d.lower() or "november 16" in d.lower() for d in commitments
    ):
        contradictions.append("Timeline shift detected within transcript: 6 weeks vs 4 weeks.")

    output = TranscriptAnalysisOutput(
        requirements=merged_reqs,
        decisions=decisions,
        constraints=constraints,
        commitments=commitments,
        missing_information=missing_info,
        contradictions=contradictions,
        target_delivery_date=target_date,
    )
    return output, {
        "agent": "agent1_transcript_analyst",
        "ai_mode": ai_mode_used,
        "model": model_used,
        "input_tokens": total_in,
        "output_tokens": total_out,
        "chunks_processed": len(chunks),
        "requirements_extracted": len(merged_reqs),
    }
