"""Polite, resumable, idempotent crawler with persistent manifest and version tracking."""

import asyncio
import logging
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser
import httpx

from app.config import get_settings
from app.database import get_connection
from .parser import compute_article_id, parse_article_html, save_normalized_article
from .sitemap import SitemapEntry, fetch_sitemap_entries

logger = logging.getLogger("task1.ingestion.crawler")


class RateLimiter:
    """Simple async rate limiter enforcing minimum spacing between HTTP requests."""

    def __init__(self, rps: float) -> None:
        self.min_interval = 1.0 / max(rps, 0.1)
        self._lock = asyncio.Lock()
        self._last_request_ts = 0.0

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_request_ts
            if elapsed < self.min_interval:
                await asyncio.sleep(self.min_interval - elapsed)
            self._last_request_ts = time.monotonic()


async def _load_robots_parser(sitemap_url: str, client: httpx.AsyncClient) -> Optional[RobotFileParser]:
    """Fetch robots.txt politely; if missing or unreachable, proceed conservatively."""
    parsed = urlparse(sitemap_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    try:
        resp = await client.get(robots_url, timeout=10.0)
        if resp.status_code == 200:
            rp.parse(resp.text.splitlines())
            return rp
    except Exception as exc:
        logger.debug("Could not fetch robots.txt (%s): %s", robots_url, exc)
    return None


async def _fetch_with_retries(
    url: str,
    client: httpx.AsyncClient,
    rate_limiter: RateLimiter,
    max_retries: int,
    timeout_seconds: int,
) -> str:
    """Fetch a single URL with exponential backoff on transient failures."""
    last_exc: Optional[Exception] = None
    for attempt in range(max_retries + 1):
        await rate_limiter.wait()
        try:
            resp = await client.get(url, timeout=float(timeout_seconds), follow_redirects=True)
            if resp.status_code in (429, 500, 502, 503, 504):
                raise httpx.HTTPStatusError(
                    f"Transient HTTP {resp.status_code}",
                    request=resp.request,
                    response=resp,
                )
            resp.raise_for_status()
            return resp.text
        except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
            last_exc = exc
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code not in (
                429, 500, 502, 503, 504
            ):
                raise
            if attempt < max_retries:
                backoff = min(2 ** attempt * 0.5, 8.0)
                logger.warning("Retry %d/%d for %s after %s (sleep %.1fs)", attempt + 1, max_retries, url, exc, backoff)
                await asyncio.sleep(backoff)
    raise RuntimeError(f"Failed after {max_retries + 1} attempts: {last_exc}")


async def run_ingestion_job(
    *,
    trigger_type: str = "manual",
    limit: Optional[int] = None,
    resume_run_id: Optional[str] = None,
    retry_failed_only: bool = False,
    db_path: Optional[str] = None,
    raw_data_dir: Optional[Path] = None,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    post_article_hook: Optional[Callable[[dict[str, Any]], Any]] = None,
) -> dict[str, Any]:
    """
    Execute or resume a sitemap crawl & article ingestion job.
    - Respects existing unchanged articles via lastmod + content_hash.
    - Saves progress per article so interrupted runs can resume cleanly.
    - Deactivates articles removed from the full sitemap (when limit is None).
    """
    settings = get_settings()
    raw_dir = raw_data_dir or settings.resolve_path(settings.task1_raw_data_dir)
    now_iso = datetime.now(timezone.utc).isoformat()
    run_id = resume_run_id or f"run_{uuid.uuid4().hex[:12]}"

    conn = get_connection(db_path)
    headers = {"User-Agent": "AI-Tech-Consultant-KnowledgeBrain/1.0 (+educational-capstone)"}
    client_kwargs: dict[str, Any] = {
        "headers": headers,
        "timeout": float(settings.crawl_timeout_seconds),
    }
    if transport is not None:
        client_kwargs["transport"] = transport

    try:
        async with httpx.AsyncClient(**client_kwargs) as client:
            robots = await _load_robots_parser(settings.sitemap_url, client)

            if resume_run_id:
                existing_run = conn.execute(
                    "SELECT * FROM ingestion_runs WHERE id = ?", (resume_run_id,)
                ).fetchone()
                if not existing_run:
                    raise ValueError(f"Run ID '{resume_run_id}' not found")
                pending_rows = conn.execute(
                    "SELECT url, sitemap_lastmod FROM ingestion_manifest_items WHERE last_run_id = ? AND status IN ('pending', 'failed')",
                    (resume_run_id,),
                ).fetchall()
                entries = [SitemapEntry(url=r["url"], lastmod=r["sitemap_lastmod"]) for r in pending_rows]
                conn.execute(
                    "UPDATE ingestion_runs SET status = 'running', trigger_type = 'resume' WHERE id = ?",
                    (run_id,),
                )
                conn.commit()
            else:
                all_entries = await fetch_sitemap_entries(settings.sitemap_url, client)
                if retry_failed_only:
                    failed_urls = {
                        r["url"]
                        for r in conn.execute(
                            "SELECT url FROM ingestion_manifest_items WHERE status = 'failed'"
                        ).fetchall()
                    }
                    entries = [e for e in all_entries if e.url in failed_urls]
                else:
                    entries = all_entries[:limit] if (limit and limit > 0) else all_entries

                conn.execute(
                    """
                    INSERT INTO ingestion_runs
                    (id, trigger_type, status, limit_count, total_urls, started_at)
                    VALUES (?, ?, 'running', ?, ?, ?)
                    """,
                    (run_id, trigger_type, limit or 0, len(entries), now_iso),
                )
                for entry in entries:
                    conn.execute(
                        """
                        INSERT INTO ingestion_manifest_items (url, last_run_id, sitemap_lastmod, status, retry_count, last_error, updated_at)
                        VALUES (?, ?, ?, 'pending', 0, '', ?)
                        ON CONFLICT(url) DO UPDATE SET
                            last_run_id = excluded.last_run_id,
                            sitemap_lastmod = excluded.sitemap_lastmod,
                            status = 'pending',
                            last_error = '',
                            updated_at = excluded.updated_at
                        """,
                        (entry.url, run_id, entry.lastmod, now_iso),
                    )
                conn.commit()

                # Detect removed articles ONLY on full uncapped sitemap scans
                if not limit and not retry_failed_only and all_entries:
                    sitemap_urls = {e.url for e in all_entries}
                    active_rows = conn.execute(
                        "SELECT id, url FROM articles WHERE status = 'active'"
                    ).fetchall()
                    removed_count = 0
                    for row in active_rows:
                        if row["url"] not in sitemap_urls:
                            conn.execute(
                                "UPDATE articles SET status = 'removed', updated_at = ? WHERE id = ?",
                                (now_iso, row["id"]),
                            )
                            conn.execute(
                                "UPDATE ingestion_manifest_items SET status = 'removed', updated_at = ? WHERE url = ?",
                                (now_iso, row["url"]),
                            )
                            removed_count += 1
                    if removed_count:
                        conn.execute(
                            "UPDATE ingestion_runs SET removed_count = ? WHERE id = ?",
                            (removed_count, run_id),
                        )
                        conn.commit()

            # Process pending entries with bounded concurrency and rate limiting
            semaphore = asyncio.Semaphore(max(1, settings.crawl_max_concurrency))
            rate_limiter = RateLimiter(settings.crawl_rate_limit_rps)
            stats = {"new": 0, "updated": 0, "unchanged": 0, "failed": 0, "processed": 0}
            db_lock = asyncio.Lock()

            async def _process_entry(entry: SitemapEntry) -> None:
                item_now = datetime.now(timezone.utc).isoformat()

                if robots and not robots.can_fetch("*", entry.url):
                    async with db_lock:
                        conn.execute(
                            "UPDATE ingestion_manifest_items SET status = 'skipped', last_error = 'Disallowed by robots.txt', updated_at = ? WHERE url = ?",
                            (item_now, entry.url),
                        )
                        stats["unchanged"] += 1
                        stats["processed"] += 1
                        conn.commit()
                    return

                # Check manifest/DB to skip unchanged articles BEFORE downloading if lastmod matches
                async with db_lock:
                    existing = conn.execute(
                        "SELECT id, last_modified, content_hash, version, title, plain_text, normalized_json_path, status FROM articles WHERE url = ?",
                        (entry.url,),
                    ).fetchone()

                if (
                    existing
                    and existing["status"] == "active"
                    and entry.lastmod
                    and existing["last_modified"] == entry.lastmod
                ):
                    async with db_lock:
                        conn.execute(
                            "UPDATE ingestion_manifest_items SET status = 'done', updated_at = ? WHERE url = ?",
                            (item_now, entry.url),
                        )
                        stats["unchanged"] += 1
                        stats["processed"] += 1
                        conn.execute(
                            "UPDATE ingestion_runs SET unchanged_count = unchanged_count + 1, processed_count = processed_count + 1 WHERE id = ?",
                            (run_id,),
                        )
                        conn.commit()
                    return

                async with semaphore:
                    try:
                        html = await _fetch_with_retries(
                            entry.url,
                            client,
                            rate_limiter,
                            settings.crawl_max_retries,
                            settings.crawl_timeout_seconds,
                        )
                        parsed = parse_article_html(entry.url, html, last_modified=entry.lastmod)
                        article_id = parsed["article_id"]

                        # Check if content hash is actually unchanged
                        if (
                            existing
                            and existing["status"] == "active"
                            and existing["content_hash"] == parsed["content_hash"]
                        ):
                            async with db_lock:
                                conn.execute(
                                    "UPDATE articles SET last_modified = ?, last_ingested_at = ?, updated_at = ? WHERE id = ?",
                                    (entry.lastmod, item_now, item_now, article_id),
                                )
                                conn.execute(
                                    "UPDATE ingestion_manifest_items SET status = 'done', updated_at = ? WHERE url = ?",
                                    (item_now, entry.url),
                                )
                                stats["unchanged"] += 1
                                stats["processed"] += 1
                                conn.execute(
                                    "UPDATE ingestion_runs SET unchanged_count = unchanged_count + 1, processed_count = processed_count + 1 WHERE id = ?",
                                    (run_id,),
                                )
                                conn.commit()
                            return

                        json_path = save_normalized_article(parsed, raw_dir)

                        async with db_lock:
                            if existing:
                                # Preserve previous version before updating
                                conn.execute(
                                    """
                                    INSERT INTO article_versions
                                    (article_id, version, content_hash, title, plain_text, normalized_json_path, captured_at)
                                    VALUES (?, ?, ?, ?, ?, ?, ?)
                                    """,
                                    (
                                        existing["id"],
                                        existing["version"],
                                        existing["content_hash"],
                                        existing["title"],
                                        existing["plain_text"],
                                        existing["normalized_json_path"],
                                        item_now,
                                    ),
                                )
                                new_version = int(existing["version"]) + 1
                                conn.execute(
                                    """
                                    UPDATE articles
                                    SET title = ?, section_category = ?, last_modified = ?, content_hash = ?,
                                        status = 'active', normalized_json_path = ?, plain_text = ?,
                                        word_count = ?, image_count = ?, version = ?, last_ingested_at = ?, updated_at = ?
                                    WHERE id = ?
                                    """,
                                    (
                                        parsed["title"],
                                        parsed["section_category"],
                                        entry.lastmod,
                                        parsed["content_hash"],
                                        str(json_path),
                                        parsed["plain_text"],
                                        parsed["word_count"],
                                        len(parsed["images"]),
                                        new_version,
                                        item_now,
                                        item_now,
                                        article_id,
                                    ),
                                )
                                parsed["version"] = new_version
                                stats["updated"] += 1
                                run_col = "updated_count"
                            else:
                                conn.execute(
                                    """
                                    INSERT INTO articles
                                    (id, url, title, section_category, last_modified, content_hash, status,
                                     normalized_json_path, plain_text, word_count, image_count, version,
                                     first_ingested_at, last_ingested_at, updated_at)
                                    VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, 1, ?, ?, ?)
                                    """,
                                    (
                                        article_id,
                                        entry.url,
                                        parsed["title"],
                                        parsed["section_category"],
                                        entry.lastmod,
                                        parsed["content_hash"],
                                        str(json_path),
                                        parsed["plain_text"],
                                        parsed["word_count"],
                                        len(parsed["images"]),
                                        item_now,
                                        item_now,
                                        item_now,
                                    ),
                                )
                                parsed["version"] = 1
                                stats["new"] += 1
                                run_col = "new_count"

                            conn.execute(
                                "UPDATE ingestion_manifest_items SET status = 'done', last_error = '', updated_at = ? WHERE url = ?",
                                (item_now, entry.url),
                            )
                            stats["processed"] += 1
                            conn.execute(
                                f"UPDATE ingestion_runs SET {run_col} = {run_col} + 1, processed_count = processed_count + 1 WHERE id = ?",
                                (run_id,),
                            )
                            conn.commit()

                        # Run post-article processing serialized under db_lock so SQLite connections never contend
                        if post_article_hook is not None:
                            async with db_lock:
                                maybe_coro = post_article_hook(parsed)
                                if asyncio.iscoroutine(maybe_coro):
                                    await maybe_coro

                    except Exception as exc:
                        logger.error("Failed ingesting %s: %s", entry.url, exc)
                        async with db_lock:
                            try:
                                conn.execute(
                                    """
                                    UPDATE ingestion_manifest_items
                                    SET status = 'failed', retry_count = retry_count + 1, last_error = ?, updated_at = ?
                                    WHERE url = ?
                                    """,
                                    (str(exc)[:500], item_now, entry.url),
                                )
                                stats["failed"] += 1
                                stats["processed"] += 1
                                conn.execute(
                                    "UPDATE ingestion_runs SET failed_count = failed_count + 1, processed_count = processed_count + 1 WHERE id = ?",
                                    (run_id,),
                                )
                                conn.commit()
                            except Exception as db_exc:
                                logger.error("Failed recording error state for %s: %s", entry.url, db_exc)

            await asyncio.gather(*[_process_entry(e) for e in entries])

            finished_iso = datetime.now(timezone.utc).isoformat()
            final_status = "completed" if stats["failed"] == 0 else "partial"
            conn.execute(
                "UPDATE ingestion_runs SET status = ?, finished_at = ? WHERE id = ?",
                (final_status, finished_iso, run_id),
            )
            conn.commit()

            run_row = dict(
                conn.execute("SELECT * FROM ingestion_runs WHERE id = ?", (run_id,)).fetchone()
            )
            return run_row
    finally:
        conn.close()
