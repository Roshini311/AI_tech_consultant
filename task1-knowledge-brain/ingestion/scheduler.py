"""Daily scheduled incremental ingestion using APScheduler."""

import logging
from typing import Optional
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import get_settings
from ingestion.pipeline import run_full_ingestion_pipeline

logger = logging.getLogger("task1.ingestion.scheduler")

_scheduler: Optional[AsyncIOScheduler] = None


async def _scheduled_daily_sync() -> None:
    logger.info("Starting scheduled daily sitemap ingestion job...")
    try:
        summary = await run_full_ingestion_pipeline(trigger_type="scheduled", limit=None)
        logger.info("Scheduled daily ingestion finished: %s", summary)
    except Exception as exc:
        logger.exception("Scheduled daily ingestion failed: %s", exc)


def start_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return _scheduler

    settings = get_settings()
    _scheduler = AsyncIOScheduler(timezone="UTC")
    _scheduler.add_job(
        _scheduled_daily_sync,
        trigger=CronTrigger(
            hour=settings.daily_ingestion_cron_hour,
            minute=settings.daily_ingestion_cron_minute,
        ),
        id="daily_knowledge_sync",
        replace_existing=True,
    )
    _scheduler.start()
    logger.info(
        "Daily ingestion scheduler started (UTC %02d:%02d)",
        settings.daily_ingestion_cron_hour,
        settings.daily_ingestion_cron_minute,
    )
    return _scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def get_scheduler_info() -> dict:
    if _scheduler is None or not _scheduler.running:
        return {"running": False, "next_run_time": None}
    job = _scheduler.get_job("daily_knowledge_sync")
    return {
        "running": True,
        "next_run_time": job.next_run_time.isoformat() if job and job.next_run_time else None,
    }
