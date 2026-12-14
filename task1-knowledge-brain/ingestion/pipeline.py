"""End-to-end ingestion pipeline: crawl -> multimodal vision -> chunking -> vector indexing."""

import logging
from pathlib import Path
from typing import Any, Optional
import httpx

from app.database import get_connection
from ingestion.crawler import run_ingestion_job
from multimodal.vision import process_article_images
from retrieval.chunker import build_article_chunks
from retrieval.vector_store import delete_article_vectors, upsert_article_chunks

logger = logging.getLogger("task1.ingestion.pipeline")


async def run_full_ingestion_pipeline(
    *,
    trigger_type: str = "manual",
    limit: Optional[int] = None,
    resume_run_id: Optional[str] = None,
    retry_failed_only: bool = False,
    db_path: Optional[str] = None,
    raw_data_dir: Optional[Path] = None,
    images_dir: Optional[Path] = None,
    transport: Optional[httpx.AsyncBaseTransport] = None,
) -> dict[str, Any]:
    """Run sitemap crawl plus multimodal vision processing, chunking, and vector upsert."""

    async def _index_article(article: dict[str, Any]) -> None:
        img_records = await process_article_images(
            article,
            db_path=db_path,
            images_dir=images_dir,
            transport=transport,
        )
        chunks = build_article_chunks(article, image_records=img_records)
        await upsert_article_chunks(article["article_id"], chunks, db_path=db_path)

    run_summary = await run_ingestion_job(
        trigger_type=trigger_type,
        limit=limit,
        resume_run_id=resume_run_id,
        retry_failed_only=retry_failed_only,
        db_path=db_path,
        raw_data_dir=raw_data_dir,
        transport=transport,
        post_article_hook=_index_article,
    )

    # Clean up vectors for deactivated/removed articles
    conn = get_connection(db_path)
    try:
        removed_rows = conn.execute(
            "SELECT id FROM articles WHERE status = 'removed'"
        ).fetchall()
        for row in removed_rows:
            delete_article_vectors(row["id"], db_path=db_path)
    finally:
        conn.close()

    return run_summary
