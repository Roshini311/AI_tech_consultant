"""Semantic, structure-aware chunker preserving tables, steps, and screenshot links."""

from typing import Any


def _split_table_preserving_header(
    table_block: dict[str, Any],
    max_chars: int = 1600,
) -> list[str]:
    """Split large tables by row batches while repeating the markdown header in every chunk."""
    headers = table_block.get("headers") or []
    rows = table_block.get("rows") or []
    if not rows:
        return [table_block.get("markdown", "")]

    header_prefix = ""
    if headers:
        header_prefix = " | ".join(headers) + "\n" + " | ".join(["---"] * len(headers))

    chunks: list[str] = []
    current_lines: list[str] = [header_prefix] if header_prefix else []
    current_len = len(header_prefix)

    for row in rows:
        row_str = " | ".join(row)
        if current_lines and current_len + len(row_str) + 1 > max_chars:
            chunks.append("\n".join(current_lines))
            current_lines = [header_prefix] if header_prefix else []
            current_len = len(header_prefix)
        current_lines.append(row_str)
        current_len += len(row_str) + 1

    if current_lines:
        chunks.append("\n".join(current_lines))
    return chunks


def _chunk_text_with_overlap(text: str, max_chars: int = 1600, overlap_chars: int = 220) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        if end < len(text):
            # Prefer breaking on sentence/space boundary
            boundary = text.rfind(". ", start + int(max_chars * 0.6), end)
            if boundary == -1:
                boundary = text.rfind(" ", start + int(max_chars * 0.6), end)
            if boundary > start:
                end = boundary + 1
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap_chars, start + 1)
    return chunks


def build_article_chunks(
    article: dict[str, Any],
    image_records: list[dict[str, Any]] | None = None,
    max_chars: int = 1600,
    overlap_chars: int = 200,
) -> list[dict[str, Any]]:
    """
    Convert a normalized article + processed screenshot records into semantic chunks.
    Preserves headings, instructions/prerequisites together, table headers, and image metadata.
    """
    images_by_section: dict[str, list[dict[str, Any]]] = {}
    for img in image_records or []:
        sec_key = (img.get("section_heading") or "Overview").strip().lower()
        images_by_section.setdefault(sec_key, []).append(img)

    raw_chunks: list[dict[str, Any]] = []
    sections = article.get("sections") or []

    for sec in sections:
        heading = sec.get("heading") or article.get("title") or "Overview"
        sec_key = heading.strip().lower()
        sec_images = images_by_section.get(sec_key, [])

        # Accumulate non-table blocks together so prerequisites + steps stay together
        prose_buffer: list[str] = []
        section_pieces: list[str] = []

        def _flush_prose() -> None:
            nonlocal prose_buffer
            if prose_buffer:
                combined = "\n\n".join(prose_buffer)
                section_pieces.extend(_chunk_text_with_overlap(combined, max_chars=max_chars, overlap_chars=overlap_chars))
                prose_buffer = []

        for blk in sec.get("blocks") or []:
            btype = blk.get("type", "paragraph")
            if btype == "table":
                _flush_prose()
                section_pieces.extend(_split_table_preserving_header(blk, max_chars=max_chars))
            else:
                txt = (blk.get("text") or "").strip()
                if txt:
                    # If adding this block would blow past max_chars and buffer already has substantial content,
                    # only flush if it's not a prerequisite immediately preceding procedural_steps.
                    joined_len = sum(len(p) for p in prose_buffer) + len(txt)
                    if joined_len > max_chars and btype != "procedural_steps" and prose_buffer:
                        _flush_prose()
                    prose_buffer.append(txt)

        _flush_prose()

        # Append screenshot descriptions into the section's chunks (or create a dedicated visual chunk if text is empty)
        img_notes: list[str] = []
        img_ids: list[str] = []
        img_refs: list[dict[str, str]] = []
        for img in sec_images:
            img_ids.append(img["id"])
            img_refs.append({
                "image_id": img["id"],
                "image_url": img["image_url"],
                "local_path": img.get("local_path", ""),
                "alt_text": img.get("alt_text", ""),
                "section_heading": heading,
            })
            ui_labels = img.get("extracted_ui_labels") or []
            label_str = f" Visible UI labels: {', '.join(ui_labels)}." if ui_labels else ""
            img_notes.append(f"[Screenshot: {img.get('vision_description', '')}{label_str}]".strip())

        if not section_pieces and img_notes:
            section_pieces = ["\n".join(img_notes)]
            img_notes = []

        for idx_in_sec, piece in enumerate(section_pieces):
            full_text = f"Article: {article['title']}\nSection: {heading}\n\n{piece}"
            if idx_in_sec == 0 and img_notes:
                full_text += "\n\n" + "\n".join(img_notes)

            raw_chunks.append({
                "section_heading": heading,
                "content": full_text.strip(),
                "image_ids": img_ids if idx_in_sec == 0 else [],
                "image_refs": img_refs if idx_in_sec == 0 else [],
            })

    # Fallback if article had no sections
    if not raw_chunks and article.get("plain_text"):
        for piece in _chunk_text_with_overlap(article["plain_text"], max_chars=max_chars, overlap_chars=overlap_chars):
            raw_chunks.append({
                "section_heading": article.get("title", "Overview"),
                "content": f"Article: {article.get('title', '')}\n\n{piece}",
                "image_ids": [],
                "image_refs": [],
            })

    final_chunks: list[dict[str, Any]] = []
    for idx, ch in enumerate(raw_chunks):
        chunk_id = f"{article['article_id']}_c{idx}"
        final_chunks.append({
            "id": chunk_id,
            "article_id": article["article_id"],
            "chunk_index": idx,
            "section_heading": ch["section_heading"],
            "content": ch["content"],
            "token_estimate": max(1, len(ch["content"]) // 4),
            "image_ids": ch["image_ids"],
            "metadata": {
                "stable_id": chunk_id,
                "article_id": article["article_id"],
                "article_title": article.get("title", ""),
                "article_url": article.get("url", ""),
                "section_category": article.get("section_category", ""),
                "section_heading": ch["section_heading"],
                "image_refs": ch["image_refs"],
                "content_hash": article.get("content_hash", ""),
                "version": article.get("version", 1),
            },
        })

    return final_chunks
