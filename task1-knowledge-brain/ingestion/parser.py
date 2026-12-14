"""Clean HTML article parser preserving structure, tables, steps, and screenshot context."""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urljoin
from bs4 import BeautifulSoup, Tag


NOISE_TAGS = ["nav", "header", "footer", "aside", "script", "style", "noscript", "iframe", "form"]
NOISE_CLASS_KEYWORDS = (
    "navbar",
    "nav-",
    "footer",
    "sidebar",
    "breadcrumb",
    "cookie",
    "advertisement",
    "ad-banner",
    "social-share",
    "related-articles",
    "feedback-widget",
    "portal-header",
)


def compute_article_id(url: str) -> str:
    return hashlib.sha256(url.strip().encode("utf-8")).hexdigest()[:16]


def compute_content_hash(plain_text: str, image_urls: list[str]) -> str:
    payload = plain_text.strip() + "\n" + "|".join(sorted(image_urls))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _is_noise_element(tag: Tag) -> bool:
    if not isinstance(tag, Tag) or tag.attrs is None:
        return False
    classes = " ".join(tag.get("class") or []).lower()
    el_id = (tag.get("id") or "").lower()
    combined = f"{classes} {el_id}"
    return any(kw in combined for kw in NOISE_CLASS_KEYWORDS)


def _find_main_container(soup: BeautifulSoup) -> Tag:
    """Locate the main support article body across common helpdesk layouts (including Freshdesk/BD)."""
    selectors = [
        "article.article-body",
        "div.article-body",
        "section.article-info",
        "div#article-body",
        "div.solution-article",
        "main article",
        "article",
        "main",
    ]
    for sel in selectors:
        found = soup.select_one(sel)
        if found and len(found.get_text(strip=True)) > 40:
            return found
    return soup.body or soup


def _clean_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _extract_table(table_tag: Tag) -> dict[str, Any]:
    headers: list[str] = []
    rows: list[list[str]] = []

    thead = table_tag.find("thead")
    if thead:
        headers = [_clean_whitespace(th.get_text(" ", strip=True)) for th in thead.find_all(["th", "td"])]

    for tr in table_tag.find_all("tr"):
        if thead and tr.parent == thead:
            continue
        cells = [_clean_whitespace(c.get_text(" ", strip=True)) for c in tr.find_all(["th", "td"])]
        if not cells:
            continue
        if not headers and tr.find("th"):
            headers = cells
        else:
            rows.append(cells)

    lines: list[str] = []
    if headers:
        lines.append(" | ".join(headers))
        lines.append(" | ".join(["---"] * len(headers)))
    for row in rows:
        lines.append(" | ".join(row))

    return {
        "type": "table",
        "headers": headers,
        "rows": rows,
        "markdown": "\n".join(lines),
    }


def parse_article_html(
    url: str,
    html: str,
    last_modified: str = "",
) -> dict[str, Any]:
    """
    Parse raw HTML into a normalized, inspectable article dictionary.
    Preserves headings, paragraphs, lists, tables, procedural steps, and screenshot associations.
    """
    soup = BeautifulSoup(html, "html.parser")

    # Extract title before stripping header elements
    h1 = soup.find("h1")
    title = _clean_whitespace(h1.get_text(" ", strip=True)) if h1 else ""
    if not title and soup.title:
        title = _clean_whitespace(soup.title.get_text(" ", strip=True))

    # Extract category/breadcrumb hint if present before noise removal
    section_category = ""
    bc = soup.select_one(".breadcrumb, nav.breadcrumb, ol.breadcrumb")
    if bc:
        crumbs = [_clean_whitespace(a.get_text(" ", strip=True)) for a in bc.find_all("a")]
        crumbs = [c for c in crumbs if c and c.lower() not in ("home", "solutions", "support")]
        if crumbs:
            section_category = " > ".join(crumbs)

    # Remove noise tags and noise classes
    for tag_name in NOISE_TAGS:
        for el in soup.find_all(tag_name):
            el.decompose()
    for el in list(soup.find_all(True)):
        if _is_noise_element(el):
            el.decompose()

    main = _find_main_container(soup)

    sections: list[dict[str, Any]] = []
    current_heading = title or "Overview"
    current_blocks: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    seen_img_urls: set[str] = set()
    recent_text_buffer: list[str] = []

    def _flush_section() -> None:
        nonlocal current_blocks
        if current_blocks:
            sections.append({"heading": current_heading, "blocks": current_blocks})
            current_blocks = []

    # Walk direct semantic elements in document order
    target_tags = ["h1", "h2", "h3", "h4", "p", "ul", "ol", "table", "pre", "blockquote", "img"]
    processed_imgs: set[int] = set()

    for el in main.find_all(target_tags):
        # Skip nested elements inside lists/tables that we handle at parent level
        if el.name in ("p", "img") and el.find_parent(["table", "ul", "ol"]):
            if el.name == "img":
                # Still capture images embedded inside lists/tables with surrounding item text
                pass
            else:
                continue

        if el.name in ("h1", "h2", "h3", "h4"):
            heading_text = _clean_whitespace(el.get_text(" ", strip=True))
            if not heading_text or heading_text == title:
                continue
            _flush_section()
            current_heading = heading_text
            recent_text_buffer.append(heading_text)

        elif el.name == "p":
            # Check for inline images inside paragraph
            for img in el.find_all("img"):
                src = (img.get("src") or img.get("data-src") or "").strip()
                if src and not src.startswith("data:"):
                    abs_src = urljoin(url, src)
                    if abs_src not in seen_img_urls:
                        seen_img_urls.add(abs_src)
                        processed_imgs.add(id(img))
                        nearby = " ".join(recent_text_buffer[-2:])
                        images.append({
                            "image_id": hashlib.sha256(f"{url}|{abs_src}".encode()).hexdigest()[:16],
                            "image_url": abs_src,
                            "alt_text": _clean_whitespace(img.get("alt") or ""),
                            "section_heading": current_heading,
                            "nearby_text": nearby[:600],
                        })

            text = _clean_whitespace(el.get_text(" ", strip=True))
            if text:
                is_step = bool(re.match(r"^(step\s*\d+|\d+[\.\)])\s+", text.lower()))
                current_blocks.append({"type": "instruction" if is_step else "paragraph", "text": text})
                recent_text_buffer.append(text)

        elif el.name in ("ul", "ol"):
            # Skip nested sublists (handled via direct text or parent)
            if el.find_parent(["ul", "ol"]):
                continue
            items = []
            for idx, li in enumerate(el.find_all("li", recursive=False), start=1):
                li_text = _clean_whitespace(li.get_text(" ", strip=True))
                if li_text:
                    prefix = f"{idx}. " if el.name == "ol" else "- "
                    items.append(f"{prefix}{li_text}")
                for img in li.find_all("img"):
                    src = (img.get("src") or img.get("data-src") or "").strip()
                    if src and not src.startswith("data:"):
                        abs_src = urljoin(url, src)
                        if abs_src not in seen_img_urls:
                            seen_img_urls.add(abs_src)
                            processed_imgs.add(id(img))
                            images.append({
                                "image_id": hashlib.sha256(f"{url}|{abs_src}".encode()).hexdigest()[:16],
                                "image_url": abs_src,
                                "alt_text": _clean_whitespace(img.get("alt") or ""),
                                "section_heading": current_heading,
                                "nearby_text": li_text[:600],
                            })
            if items:
                block_type = "procedural_steps" if el.name == "ol" else "list"
                joined = "\n".join(items)
                current_blocks.append({"type": block_type, "items": items, "text": joined})
                recent_text_buffer.append(joined[:400])

        elif el.name == "table":
            tbl = _extract_table(el)
            if tbl["markdown"]:
                current_blocks.append(tbl)
                recent_text_buffer.append(tbl["markdown"][:400])

        elif el.name in ("pre", "blockquote"):
            text = _clean_whitespace(el.get_text(" ", strip=True))
            if text:
                current_blocks.append({"type": el.name, "text": text})
                recent_text_buffer.append(text)

        elif el.name == "img" and id(el) not in processed_imgs:
            src = (el.get("src") or el.get("data-src") or "").strip()
            if src and not src.startswith("data:"):
                abs_src = urljoin(url, src)
                if abs_src not in seen_img_urls:
                    seen_img_urls.add(abs_src)
                    nearby = " ".join(recent_text_buffer[-2:])
                    images.append({
                        "image_id": hashlib.sha256(f"{url}|{abs_src}".encode()).hexdigest()[:16],
                        "image_url": abs_src,
                        "alt_text": _clean_whitespace(el.get("alt") or ""),
                        "section_heading": current_heading,
                        "nearby_text": nearby[:600],
                    })

    _flush_section()

    # Fallback if structured tags yielded little text
    plain_parts: list[str] = []
    if title:
        plain_parts.append(title)
    for sec in sections:
        if sec["heading"] and sec["heading"] != title:
            plain_parts.append(f"## {sec['heading']}")
        for blk in sec["blocks"]:
            plain_parts.append(blk.get("markdown") or blk.get("text") or "")

    plain_text = "\n\n".join(p for p in plain_parts if p).strip()
    if not plain_text:
        plain_text = _clean_whitespace(main.get_text(" ", strip=True))
        if plain_text:
            sections = [{"heading": title or "Content", "blocks": [{"type": "paragraph", "text": plain_text}]}]

    image_urls = [img["image_url"] for img in images]
    now_iso = datetime.now(timezone.utc).isoformat()
    article_id = compute_article_id(url)

    return {
        "article_id": article_id,
        "url": url,
        "title": title or url.rstrip("/").split("/")[-1].replace("-", " ").title(),
        "section_category": section_category,
        "last_modified": last_modified,
        "content_hash": compute_content_hash(plain_text, image_urls),
        "ingestion_timestamp": now_iso,
        "sections": sections,
        "images": images,
        "plain_text": plain_text,
        "word_count": len(plain_text.split()),
    }


def save_normalized_article(article: dict[str, Any], raw_data_dir: Path) -> Path:
    """Persist normalized JSON artifact for independent inspection."""
    raw_data_dir.mkdir(parents=True, exist_ok=True)
    out_path = raw_data_dir / f"{article['article_id']}.json"
    out_path.write_text(json.dumps(article, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_path
