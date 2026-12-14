"""XML sitemap downloader, parser, URL validator, and deduplicator."""

import logging
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse, urlunparse
import httpx

logger = logging.getLogger("task1.ingestion.sitemap")


@dataclass(frozen=True)
class SitemapEntry:
    """Validated, normalized entry extracted from an XML sitemap."""

    url: str
    lastmod: str = ""


def normalize_url(raw_url: str) -> Optional[str]:
    """Validate and normalize an HTTP/HTTPS URL, stripping fragments."""
    candidate = (raw_url or "").strip()
    if not candidate:
        return None
    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    # Strip URL fragments and normalize trailing spaces
    clean = parsed._replace(fragment="")
    return urlunparse(clean)


def is_article_url(url: str) -> bool:
    """Filter out non-article assets or support portal folder/index pages."""
    lower = url.lower().rstrip("/")
    skip_extensions = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".pdf", ".css", ".js", ".xml")
    if lower.endswith(skip_extensions):
        return False
    # For Freshdesk/Brilliant Directories sitemaps, skip folder/home/portal index URLs
    if "support.brilliantdirectories.com" in lower:
        if "/support/solutions/folders/" in lower or lower.endswith(("/support/home", "/support/solutions", "/support/login", "/support/signup")):
            return False
        if "/support/solutions/articles/" not in lower and "/support/a" not in lower:
            return False
    return True


def parse_sitemap_xml(xml_text: str) -> tuple[list[str], list[SitemapEntry]]:
    """
    Parse either a <sitemapindex> or a <urlset> XML string.
    Returns (child_sitemap_urls, article_entries).
    """
    root = ET.fromstring(xml_text.strip())
    tag = root.tag.split("}")[-1].lower()

    child_sitemaps: list[str] = []
    entries: list[SitemapEntry] = []

    if tag == "sitemapindex":
        for sm in root:
            if sm.tag.split("}")[-1].lower() != "sitemap":
                continue
            loc = ""
            for child in sm:
                if child.tag.split("}")[-1].lower() == "loc" and child.text:
                    loc = child.text.strip()
            norm = normalize_url(loc)
            if norm:
                child_sitemaps.append(norm)
    elif tag == "urlset":
        for url_el in root:
            if url_el.tag.split("}")[-1].lower() != "url":
                continue
            loc = ""
            lastmod = ""
            for child in url_el:
                local_name = child.tag.split("}")[-1].lower()
                if local_name == "loc" and child.text:
                    loc = child.text.strip()
                elif local_name == "lastmod" and child.text:
                    lastmod = child.text.strip()
            norm = normalize_url(loc)
            if norm and is_article_url(norm):
                entries.append(SitemapEntry(url=norm, lastmod=lastmod))
    else:
        logger.warning("Unexpected root XML tag in sitemap: %s", root.tag)

    return child_sitemaps, entries


def deduplicate_entries(entries: list[SitemapEntry]) -> list[SitemapEntry]:
    """Deduplicate entries by normalized URL, keeping the latest lastmod if present."""
    seen: dict[str, SitemapEntry] = {}
    for entry in entries:
        existing = seen.get(entry.url)
        if existing is None or (entry.lastmod and entry.lastmod > existing.lastmod):
            seen[entry.url] = entry
    return list(seen.values())


async def fetch_sitemap_entries(
    sitemap_url: str,
    client: httpx.AsyncClient,
    max_depth: int = 2,
) -> list[SitemapEntry]:
    """Download and recursively resolve a sitemap or sitemapindex."""
    visited_sitemaps: set[str] = set()
    collected: list[SitemapEntry] = []

    async def _walk(url: str, depth: int) -> None:
        if depth > max_depth or url in visited_sitemaps:
            return
        visited_sitemaps.add(url)
        logger.info("Fetching sitemap: %s", url)
        resp = await client.get(url)
        resp.raise_for_status()
        child_sitemaps, entries = parse_sitemap_xml(resp.text)
        collected.extend(entries)
        for child_url in child_sitemaps:
            await _walk(child_url, depth + 1)

    await _walk(sitemap_url, 0)
    deduped = deduplicate_entries(collected)
    logger.info("Parsed %d unique article URLs from sitemap", len(deduped))
    return deduped
