"""FastAPI entry point for Task 3: Meeting to Scope."""

import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .config import ROOT_DIR, get_settings
from .database import get_connection, init_db
from .schemas import ApprovalDecisionRequest, MeetingProcessRequest
from agents.orchestrator import process_meeting_pipeline
from evaluation.runner import run_task3_evaluation

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("task3.meeting_to_scope")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    logger.info(
        "Meeting to Scope initialized (ai_mode=%s, kb_url=%s)",
        settings.effective_ai_mode,
        settings.knowledge_brain_url,
    )
    yield


app = FastAPI(
    title="AI Tech Consultant - Meeting to Scope (Task 3)",
    description=(
        "Multi-agent system that transforms client meeting transcripts into Scope of Work, "
        "Development Estimates, Proposals, and Follow-Up Change Comparisons."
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
        projects_count = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        pending_approvals = conn.execute(
            "SELECT COUNT(*) FROM scope_versions WHERE approval_status = 'pending_approval'"
        ).fetchone()[0]
        meetings_count = conn.execute("SELECT COUNT(*) FROM meetings").fetchone()[0]
    finally:
        conn.close()

    return {
        "status": "ok",
        "service": "task3-meeting-to-scope",
        "ai_mode": settings.effective_ai_mode,
        "model_primary": settings.claude_model_primary,
        "knowledge_brain_url": settings.knowledge_brain_url,
        "projects_count": projects_count,
        "meetings_count": meetings_count,
        "pending_approvals": pending_approvals,
    }


@app.get("/sample-transcripts")
def list_sample_transcripts():
    tdir = ROOT_DIR / "sample-data" / "transcripts"
    items = []
    if tdir.exists():
        for p in sorted(tdir.glob("*.txt")):
            items.append({
                "filename": p.name,
                "content": p.read_text(encoding="utf-8"),
            })
    return {"transcripts": items}


@app.get("/projects")
def list_projects():
    conn = get_connection()
    try:
        projects = [dict(r) for r in conn.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()]
        for p in projects:
            versions = conn.execute(
                "SELECT id, meeting_id, version_number, approval_status, reviewer_name, approved_at, created_at FROM scope_versions WHERE project_id = ? ORDER BY version_number DESC",
                (p["id"],),
            ).fetchall()
            p["versions"] = [dict(v) for v in versions]
        return {"projects": projects}
    finally:
        conn.close()


@app.get("/projects/{project_id}")
def get_project_detail(project_id: str):
    conn = get_connection()
    try:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found")
        meetings = []
        for m in conn.execute(
            "SELECT * FROM meetings WHERE project_id = ? ORDER BY created_at ASC", (project_id,)
        ).fetchall():
            md = dict(m)
            md["chunks"] = json.loads(md.pop("chunks_json", "[]") or "[]")
            md["agent_trace"] = json.loads(md.pop("agent_trace_json", "[]") or "[]")
            meetings.append(md)

        versions = []
        for v in conn.execute(
            "SELECT * FROM scope_versions WHERE project_id = ? ORDER BY version_number ASC", (project_id,)
        ).fetchall():
            vd = dict(v)
            vd["scope"] = json.loads(vd.pop("scope_json"))
            vd["estimates"] = json.loads(vd.pop("estimates_json"))
            vd["proposal"] = json.loads(vd.pop("proposal_json"))
            vd["change_report"] = json.loads(vd.pop("change_report_json") or "{}")
            versions.append(vd)

        return {
            "project": dict(proj),
            "meetings": meetings,
            "versions": versions,
        }
    finally:
        conn.close()


@app.post("/meetings/process")
async def process_meeting(req: MeetingProcessRequest):
    try:
        return await process_meeting_pipeline(req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.exception("Meeting processing failed")
        raise HTTPException(status_code=500, detail=f"Meeting processing failed: {exc}")


@app.post("/scope-versions/{version_id}/approve")
def review_scope_version(version_id: str, req: ApprovalDecisionRequest):
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = get_connection()
    try:
        sv = conn.execute("SELECT * FROM scope_versions WHERE id = ?", (version_id,)).fetchone()
        if not sv:
            raise HTTPException(status_code=404, detail="Scope version not found")

        conn.execute(
            """
            UPDATE scope_versions
            SET approval_status = ?, reviewer_name = ?, reviewer_notes = ?, approved_at = ?
            WHERE id = ?
            """,
            (req.decision, req.reviewer_name, req.notes, now_iso, version_id),
        )
        if req.decision == "approved":
            conn.execute(
                "UPDATE projects SET approved_version = ?, updated_at = ? WHERE id = ?",
                (sv["version_number"], now_iso, sv["project_id"]),
            )
        conn.commit()
        return {
            "version_id": version_id,
            "approval_status": req.decision,
            "reviewer_name": req.reviewer_name,
            "approved_at": now_iso,
        }
    finally:
        conn.close()


@app.post("/scope-versions/{version_id}/send")
def send_proposal_to_client(version_id: str):
    """Prevent unapproved documents from ever being sent to a client."""
    conn = get_connection()
    try:
        sv = conn.execute("SELECT * FROM scope_versions WHERE id = ?", (version_id,)).fetchone()
        if not sv:
            raise HTTPException(status_code=404, detail="Scope version not found")
        if sv["approval_status"] != "approved":
            raise HTTPException(
                status_code=403,
                detail="Cannot send unapproved scope/proposal to client. Human approval is mandatory.",
            )
        return {
            "status": "simulated_sent",
            "version_id": version_id,
            "approved_by": sv["reviewer_name"],
            "approved_at": sv["approved_at"],
            "notice": "Simulated client proposal delivery recorded (human approval verified).",
        }
    finally:
        conn.close()


@app.post("/evaluation/run")
async def trigger_evaluation():
    return await run_task3_evaluation()


@app.get("/evaluation/results")
def get_evaluation_results():
    conn = get_connection()
    try:
        runs = []
        for r in conn.execute(
            "SELECT * FROM eval_runs ORDER BY executed_at DESC, test_id ASC LIMIT 200"
        ).fetchall():
            d = dict(r)
            d["metrics"] = json.loads(d.pop("metrics_json", "{}") or "{}")
            d["passed"] = bool(d["passed"])
            runs.append(d)
        return {
            "service": "task3-meeting-to-scope",
            "executed_count": len(runs),
            "runs": runs,
        }
    finally:
        conn.close()
