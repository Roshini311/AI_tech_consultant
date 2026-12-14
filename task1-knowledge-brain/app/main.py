"""FastAPI entry point for Task 1: Knowledge Brain."""

import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .config import get_settings
from .database import get_connection, init_db
from .schemas import (
    EscalationCreateRequest,
    EscalationResolveRequest,
    IngestionRunRequest,
    QueryRequest,
    QueryResponse,
)
from evaluation.dataset import seed_eval_dataset
from evaluation.runner import run_task1_evaluation
from ingestion.pipeline import run_full_ingestion_pipeline
from ingestion.scheduler import get_scheduler_info, start_scheduler, stop_scheduler
from retrieval.rag import (
    answer_question,
    create_escalation_record,
    resolve_escalation_record,
)

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("task1.knowledge_brain")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed_eval_dataset()
    start_scheduler()
    logger.info(
        "Knowledge Brain initialized (ai_mode=%s, model=%s)",
        settings.effective_ai_mode,
        settings.claude_model_primary,
    )
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(
    title="AI Tech Consultant - Knowledge Brain (Task 1)",
    description=(
        "Central RAG knowledge service with sitemap ingestion, multimodal screenshot understanding, "
        "hybrid retrieval, grounded citations, and human escalations."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    conn = get_connection()
    try:
        article_count = conn.execute(
            "SELECT COUNT(*) FROM articles WHERE status = 'active'"
        ).fetchone()[0]
        chunk_count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        image_count = conn.execute("SELECT COUNT(*) FROM article_images").fetchone()[0]
        open_escalations = conn.execute(
            "SELECT COUNT(*) FROM escalations WHERE status = 'open'"
        ).fetchone()[0]
        queries_total = conn.execute("SELECT COUNT(*) FROM query_logs").fetchone()[0]
    finally:
        conn.close()

    return {
        "status": "ok",
        "service": "task1-knowledge-brain",
        "ai_mode": settings.effective_ai_mode,
        "model_primary": settings.claude_model_primary,
        "model_vision": settings.claude_model_vision,
        "articles_active": article_count,
        "chunks_indexed": chunk_count,
        "images_processed": image_count,
        "open_escalations": open_escalations,
        "queries_answered": queries_total,
    }


@app.post("/query", response_model=QueryResponse)
async def query_knowledge_brain(req: QueryRequest):
    result = await answer_question(
        question=req.question,
        top_k=req.top_k,
        retrieval_mode=req.retrieval_mode,
        auto_escalate=req.auto_escalate,
        model_override=req.model_override,
    )
    return QueryResponse(**result)


@app.post("/ingestion/run")
async def trigger_ingestion(req: IngestionRunRequest):
    try:
        summary = await run_full_ingestion_pipeline(
            trigger_type=req.trigger_type,
            limit=req.limit if req.limit and req.limit > 0 else None,
            resume_run_id=req.resume_run_id,
            retry_failed_only=req.retry_failed_only,
        )
        return {"status": "ok", "run": summary}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        logger.exception("Ingestion run failed")
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {exc}")


@app.get("/ingestion/status")
def get_ingestion_status():
    conn = get_connection()
    try:
        latest_run = conn.execute(
            "SELECT * FROM ingestion_runs ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        recent_runs = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM ingestion_runs ORDER BY started_at DESC LIMIT 10"
            ).fetchall()
        ]
        counts = conn.execute(
            """
            SELECT
                SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active_articles,
                SUM(CASE WHEN status = 'removed' THEN 1 ELSE 0 END) AS removed_articles,
                COUNT(*) AS total_articles
            FROM articles
            """
        ).fetchone()
        chunk_count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        image_count = conn.execute("SELECT COUNT(*) FROM article_images").fetchone()[0]
        failed_items = [
            dict(r)
            for r in conn.execute(
                "SELECT url, last_error, retry_count, updated_at FROM ingestion_manifest_items WHERE status = 'failed' ORDER BY updated_at DESC LIMIT 20"
            ).fetchall()
        ]
    finally:
        conn.close()

    return {
        "latest_run": dict(latest_run) if latest_run else None,
        "recent_runs": recent_runs,
        "articles_active": counts["active_articles"] or 0,
        "articles_removed": counts["removed_articles"] or 0,
        "articles_total": counts["total_articles"] or 0,
        "chunks_indexed": chunk_count,
        "images_processed": image_count,
        "failed_items": failed_items,
        "scheduler": get_scheduler_info(),
    }


@app.get("/articles")
def list_articles(
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
):
    conn = get_connection()
    try:
        if status:
            rows = conn.execute(
                "SELECT id, url, title, section_category, status, word_count, image_count, version, last_modified, last_ingested_at FROM articles WHERE status = ? ORDER BY last_ingested_at DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, url, title, section_category, status, word_count, image_count, version, last_modified, last_ingested_at FROM articles ORDER BY last_ingested_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return {"articles": [dict(r) for r in rows]}
    finally:
        conn.close()


@app.get("/images/{image_id}")
def get_image_file(image_id: str):
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT local_path FROM article_images WHERE id = ?", (image_id,)
        ).fetchone()
    finally:
        conn.close()
    if not row or not row["local_path"]:
        raise HTTPException(status_code=404, detail="Image not found locally")
    path = Path(row["local_path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="Image file missing on disk")
    return FileResponse(str(path))


@app.post("/escalations")
def create_escalation(req: EscalationCreateRequest):
    esc_id = create_escalation_record(
        question=req.question,
        escalation_reason=req.escalation_reason,
        retrieved_evidence=req.retrieved_evidence,
        context=req.context,
    )
    return {"escalation_id": esc_id, "status": "open"}


@app.get("/escalations")
def list_escalations(status: Optional[str] = Query(default=None)):
    conn = get_connection()
    try:
        if status:
            rows = conn.execute(
                "SELECT * FROM escalations WHERE status = ? ORDER BY created_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM escalations ORDER BY created_at DESC"
            ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["retrieved_evidence"] = json.loads(d.pop("retrieved_evidence_json", "[]") or "[]")
            items.append(d)

        expert_rows = conn.execute(
            "SELECT * FROM expert_knowledge ORDER BY created_at DESC LIMIT 50"
        ).fetchall()
        return {
            "escalations": items,
            "expert_knowledge": [dict(er) for er in expert_rows],
        }
    finally:
        conn.close()


@app.post("/escalations/{escalation_id}/resolve")
def resolve_escalation(escalation_id: str, req: EscalationResolveRequest):
    try:
        res = resolve_escalation_record(
            escalation_id=escalation_id,
            reviewer_name=req.reviewer_name,
            approved_answer=req.approved_answer,
            scope_note=req.scope_note,
            action=req.action,
        )
        return res
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@app.post("/evaluation/run")
async def trigger_evaluation():
    return await run_task1_evaluation()


@app.get("/evaluation/results")
def get_evaluation_results():
    conn = get_connection()
    try:
        dataset_items = [
            dict(r)
            for r in conn.execute("SELECT * FROM eval_dataset_items ORDER BY id ASC").fetchall()
        ]
        runs = []
        for r in conn.execute(
            "SELECT * FROM eval_runs ORDER BY executed_at DESC, test_id ASC LIMIT 200"
        ).fetchall():
            d = dict(r)
            d["metrics"] = json.loads(d.pop("metrics_json", "{}") or "{}")
            d["passed"] = bool(d["passed"])
            runs.append(d)
    finally:
        conn.close()

    return {
        "service": "task1-knowledge-brain",
        "dataset_count": len(dataset_items),
        "executed_count": len(runs),
        "dataset_items": dataset_items,
        "runs": runs,
    }
