"""Multi-agent orchestrator coordinating Agents 1-5, persistence, scope diffing, and human approval."""

import importlib.util
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.config import get_settings
from app.database import get_connection
from app.kb_client import KnowledgeBrainClient
from app.schemas import (
    ClientProposal,
    EstimationOutput,
    ExtractedRequirement,
    MeetingProcessRequest,
    ScopeChangeReport,
    ScopeOfWork,
)
from transcripts.processor import chunk_transcript
from .agent1_transcript_analyst import run_transcript_analyst
from .agent2_product_feasibility import run_product_feasibility
from .agent3_scope_agent import run_scope_agent
from .agent4_estimation_agent import run_estimation_agent
from .agent5_proposal_agent import run_proposal_agent


def _load_comparator():
    comp_path = Path(__file__).resolve().parents[1] / "scope-diff" / "comparator.py"
    spec = importlib.util.spec_from_file_location("scope_diff_comparator", str(comp_path))
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load scope-diff/comparator.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.compare_followup_against_baseline


compare_followup_against_baseline = _load_comparator()


async def process_meeting_pipeline(
    req: MeetingProcessRequest,
    *,
    db_path: Optional[str] = None,
    kb_client: Optional[KnowledgeBrainClient] = None,
) -> dict[str, Any]:
    """Run staged transcript chunking + Agents 1-5 + baseline diff (if follow-up) and store pending approval."""
    settings = get_settings()
    now_iso = datetime.now(timezone.utc).isoformat()
    conn = get_connection(db_path)

    try:
        # 1. Create or verify project
        project_id = req.project_id
        if project_id:
            proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not proj:
                raise ValueError(f"Project '{project_id}' not found")
            project_name = proj["name"]
            client_name = proj["client_name"]
        else:
            project_id = f"proj_{uuid.uuid4().hex[:10]}"
            project_name = req.project_name
            client_name = req.client_name
            conn.execute(
                """
                INSERT INTO projects (id, name, client_name, description, approved_version, created_at, updated_at)
                VALUES (?, ?, ?, ?, 0, ?, ?)
                """,
                (project_id, project_name, client_name, req.title, now_iso, now_iso),
            )
            conn.commit()

        # 2. Store original raw transcript + chunks
        meeting_id = f"mtg_{uuid.uuid4().hex[:10]}"
        chunks = chunk_transcript(
            req.raw_transcript,
            max_chars=settings.transcript_chunk_max_chars,
            overlap_chars=settings.transcript_chunk_overlap_chars,
        )
        conn.execute(
            """
            INSERT INTO meetings
            (id, project_id, meeting_label, title, meeting_date, is_followup, parent_meeting_id,
             raw_transcript, chunks_json, processing_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'processing', ?)
            """,
            (
                meeting_id,
                project_id,
                req.meeting_label,
                req.title,
                req.meeting_date,
                1 if req.is_followup else 0,
                req.parent_meeting_id or "",
                req.raw_transcript,
                json.dumps([c.model_dump() for c in chunks]),
                now_iso,
            ),
        )
        conn.commit()

        # 3. Run Agent 1 (Transcript Analyst)
        analysis, trace1 = await run_transcript_analyst(
            chunks=chunks,
            meeting_label=req.meeting_label,
            model_override=req.model_override,
        )

        # 4. Run Agent 2 (Product Feasibility via Task 1 Knowledge Brain REST API)
        feasible_reqs, trace2 = await run_product_feasibility(
            requirements=analysis.requirements,
            kb_client=kb_client,
            model_override=req.model_override,
        )

        # 5. If follow-up, compare against latest APPROVED baseline version!
        change_report: Optional[ScopeChangeReport] = None
        baseline_row = None
        if req.is_followup:
            baseline_row = conn.execute(
                """
                SELECT * FROM scope_versions
                WHERE project_id = ? AND approval_status = 'approved'
                ORDER BY version_number DESC LIMIT 1
                """,
                (project_id,),
            ).fetchone()
            if not baseline_row:
                raise ValueError(
                    "Follow-up comparison requires an approved baseline scope version first. "
                    "Please review and approve Meeting A's baseline before processing Meeting C."
                )

        latest_v = conn.execute(
            "SELECT COALESCE(MAX(version_number), 0) AS max_v FROM scope_versions WHERE project_id = ?",
            (project_id,),
        ).fetchone()["max_v"]
        new_version_num = int(latest_v) + 1

        effective_reqs = feasible_reqs
        if baseline_row:
            base_scope = ScopeOfWork(**json.loads(baseline_row["scope_json"]))
            base_est = EstimationOutput(**json.loads(baseline_row["estimates_json"]))
            base_prop = ClientProposal(**json.loads(baseline_row["proposal_json"]))

            # Also include previously removed/baseline reqs from project
            effective_reqs, change_report = compare_followup_against_baseline(
                baseline_version=int(baseline_row["version_number"]),
                revised_version=new_version_num,
                baseline_reqs=base_scope.confirmed_requirements,
                followup_reqs=feasible_reqs,
                baseline_timeline="; ".join(base_prop.timeline_and_milestones[-1:]),
                followup_timeline=analysis.target_delivery_date,
            )
            analysis.contradictions.extend(change_report.unresolved_conflicts)

        # 6. Run Agent 3 (Scope Agent)
        scope, trace3 = await run_scope_agent(
            project_name=project_name,
            analysis=analysis,
            feasible_reqs=effective_reqs,
            model_override=req.model_override,
        )

        # 7. Run Agent 4 (Estimation Agent)
        estimates, trace4 = await run_estimation_agent(
            scope=scope,
            model_override=req.model_override,
        )

        if change_report and baseline_row:
            base_est = EstimationOutput(**json.loads(baseline_row["estimates_json"]))
            change_report.hours_delta_likely = round(
                estimates.total_likely_hours - base_est.total_likely_hours, 1
            )

        # 8. Run Agent 5 (Proposal & Review Agent)
        proposal, trace5 = await run_proposal_agent(
            project_name=project_name,
            client_name=client_name,
            analysis=analysis,
            scope=scope,
            estimates=estimates,
            model_override=req.model_override,
        )

        # 9. Persist structured requirements & versioned scope (pending human approval!)
        for r in effective_reqs:
            conn.execute(
                """
                INSERT INTO requirements
                (id, project_id, source_meeting_id, description, source_passage, speaker, timestamp_ref,
                 origin_type, status, priority, feasibility_classification, existing_product_solution,
                 kb_citations_json, acceptance_criteria_json, dependencies_json, estimate_status,
                 version, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    description = excluded.description,
                    source_meeting_id = excluded.source_meeting_id,
                    source_passage = excluded.source_passage,
                    status = excluded.status,
                    feasibility_classification = excluded.feasibility_classification,
                    existing_product_solution = excluded.existing_product_solution,
                    kb_citations_json = excluded.kb_citations_json,
                    estimate_status = excluded.estimate_status,
                    version = excluded.version,
                    updated_at = excluded.updated_at
                """,
                (
                    f"{project_id}:{r.id}",
                    project_id,
                    meeting_id,
                    f"{r.title}: {r.description}",
                    r.source_passage,
                    r.speaker,
                    r.timestamp_ref,
                    r.origin_type,
                    r.status,
                    r.priority,
                    r.feasibility_classification or "",
                    r.existing_product_solution,
                    json.dumps(r.kb_citations),
                    json.dumps(r.acceptance_criteria),
                    json.dumps(r.dependencies),
                    r.estimate_status,
                    r.version,
                    now_iso,
                    now_iso,
                ),
            )

        version_id = f"sv_{uuid.uuid4().hex[:10]}"
        agent_trace = [trace1, trace2, trace3, trace4, trace5]
        conn.execute(
            """
            INSERT INTO scope_versions
            (id, project_id, meeting_id, version_number, scope_json, estimates_json, proposal_json,
             change_report_json, approval_status, ai_mode, model_used, prompt_version, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending_approval', ?, ?, ?, ?)
            """,
            (
                version_id,
                project_id,
                meeting_id,
                new_version_num,
                scope.model_dump_json(),
                estimates.model_dump_json(),
                proposal.model_dump_json(),
                change_report.model_dump_json() if change_report else "{}",
                trace1.get("ai_mode", settings.effective_ai_mode),
                trace1.get("model") or settings.claude_model_primary,
                settings.prompt_version_scope,
                now_iso,
            ),
        )
        conn.execute(
            "UPDATE meetings SET processing_status = 'completed', agent_trace_json = ? WHERE id = ?",
            (json.dumps(agent_trace), meeting_id),
        )
        conn.commit()

        return {
            "project_id": project_id,
            "meeting_id": meeting_id,
            "scope_version_id": version_id,
            "version_number": new_version_num,
            "approval_status": "pending_approval",
            "ai_mode": trace1.get("ai_mode", settings.effective_ai_mode),
            "model_used": trace1.get("model") or settings.claude_model_primary,
            "agent_trace": agent_trace,
            "analysis": analysis.model_dump(),
            "scope": scope.model_dump(),
            "estimates": estimates.model_dump(),
            "proposal": proposal.model_dump(),
            "change_report": change_report.model_dump() if change_report else None,
        }
    finally:
        conn.close()
