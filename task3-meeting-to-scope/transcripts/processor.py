"""Staged long-context transcript chunker preserving speakers, timestamps, and source passages."""

import re
from app.schemas import TranscriptChunk

LINE_RE = re.compile(r"^(?:\[(\d{2}:\d{2}(?::\d{2})?)\]\s*)?([A-Z][A-Za-z0-9 .'-]{1,40}):\s*(.+)$")
TS_RE = re.compile(r"\[(\d{2}:\d{2}(?::\d{2})?)\]")


def chunk_transcript(
    raw_transcript: str,
    max_chars: int = 3500,
    overlap_chars: int = 400,
) -> list[TranscriptChunk]:
    """
    Split a long transcript along utterance/line boundaries with controlled overlap,
    preserving speaker names and timestamp metadata per chunk.
    """
    lines = [ln.rstrip() for ln in (raw_transcript or "").splitlines() if ln.strip()]
    if not lines:
        return []

    chunks: list[TranscriptChunk] = []
    start_idx = 0
    chunk_num = 0

    while start_idx < len(lines):
        current_lines: list[str] = []
        current_len = 0
        idx = start_idx

        while idx < len(lines):
            ln = lines[idx]
            if current_lines and current_len + len(ln) + 1 > max_chars:
                break
            current_lines.append(ln)
            current_len += len(ln) + 1
            idx += 1

        chunk_text = "\n".join(current_lines)
        timestamps = TS_RE.findall(chunk_text)
        speakers: list[str] = []
        for cln in current_lines:
            m = LINE_RE.match(cln)
            if m:
                sp = m.group(2).strip()
                if sp not in speakers and sp.lower() not in ("meeting", "client", "consultant", "date"):
                    speakers.append(sp)

        chunks.append(
            TranscriptChunk(
                chunk_index=chunk_num,
                start_timestamp=timestamps[0] if timestamps else "",
                end_timestamp=timestamps[-1] if timestamps else "",
                speakers=speakers,
                text=chunk_text,
            )
        )
        chunk_num += 1

        if idx >= len(lines):
            break

        # Walk back lines to achieve ~overlap_chars overlap without losing utterance boundaries
        overlap_acc = 0
        back_idx = idx - 1
        while back_idx > start_idx and overlap_acc < overlap_chars:
            overlap_acc += len(lines[back_idx]) + 1
            back_idx -= 1
        start_idx = max(start_idx + 1, back_idx + 1)

    return chunks
