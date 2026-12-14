"""20-case evaluation runner for Task 3: Meeting to Scope."""

import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from app.config import ROOT_DIR, get_settings
from app.database import get_connection
from app.kb_client import KnowledgeBrainClient
from app.schemas import ApprovalDecisionRequest, MeetingProcessRequest
from agents.orchestrator import process_meeting_pipeline


EVAL_CASES = [
    {
        "id": "T3-EVAL-01",
        "scenario": "Meeting A baseline discovery (search, filters, mobile)",
        "transcript_file": "meeting_a_website_search_mobile.txt",
        "expected_min_reqs": 4,
        "expected_ref_hours": (40.0, 120.0),
        "expect_followup_diff": False,
        "test_approval_gate": True,
    },
    {
        "id": "T3-EVAL-02",
        "scenario": "Meeting B e-commerce checkout, notifications & Stripe",
        "transcript_file": "meeting_b_ecommerce_checkout_payments.txt",
        "expected_min_reqs": 4,
        "expected_ref_hours": (45.0, 140.0),
        "expect_followup_diff": False,
        "test_approval_gate": False,
    },
    {
        "id": "T3-EVAL-03",
        "scenario": "Meeting C follow-up linked to Meeting A (add/modify/remove/OOS/timeline)",
        "transcript_file": "meeting_c_followup_to_a.txt",
        "expected_min_reqs": 4,
        "expected_ref_hours": (50.0, 150.0),
        "expect_followup_diff": True,
        "test_approval_gate": True,
    },
    # 17 targeted synthetic/scenario evaluations covering extraction, feasibility, estimation, diff & approval
    *[
        {
            "id": f"T3-EVAL-{i:02d}",
            "scenario": desc,
            "inline_transcript": txt,
            "expected_min_reqs": min_reqs,
            "expected_ref_hours": ref_range,
            "expect_followup_diff": is_diff,
            "test_approval_gate": gate,
        }
        for i, (desc, txt, min_reqs, ref_range, is_diff, gate) in enumerate(
            [
                ("Single-facet category filter configuration", "[00:01:00] Client: We need a category filter on the directory sidebar.", 1, (8.0, 35.0), False, False),
                ("Radius geo-search with Google Maps API", "[00:01:10] Client: Visitors need radius location search using Google Maps autocomplete.", 1, (10.0, 45.0), False, False),
                ("Mobile 375px header fix", "[00:02:00] Client: We need a responsive mobile header fix for 375px viewports.", 1, (8.0, 40.0), False, False),
                ("Stripe recurring subscription webhooks", "[00:01:15] Client: We need Stripe payment integration and reliable subscription webhooks.", 1, (12.0, 50.0), False, False),
                ("Single-page guest checkout flow", "[00:03:00] Client: We want a streamlined single-page guest checkout flow.", 1, (10.0, 45.0), False, False),
                ("Order confirmation email + fulfillment webhook", "[00:04:00] Client: Every completed order must send an instant confirmation email and webhook.", 1, (12.0, 50.0), False, False),
                ("EU/UK VAT PDF receipt export", "[00:05:00] Client: EU buyers require downloadable PDF receipts showing VAT.", 1, (12.0, 50.0), False, False),
                ("Multi-country postal code support", "[00:01:20] Client: We need to modify location search to support multi-country postal codes.", 1, (10.0, 45.0), False, False),
                ("AI-assisted autocomplete search bar", "[00:02:10] Client: We need AI-assisted autocomplete suggestions in the main search bar.", 1, (12.0, 55.0), False, False),
                ("WCAG 2.1 AA accessibility audit", "[00:03:15] Client: We need a WCAG 2.1 AA accessibility compliance audit and keyboard fixes.", 1, (12.0, 55.0), False, False),
                ("Out-of-scope native mobile app flagging", "[00:04:00] Client: Our CEO asked for a native iOS and Android app.\n[00:04:30] Consultant: That is out-of-scope for a separate phase.", 1, (2.0, 20.0), False, False),
                ("Explicit removal detection", "[00:01:30] Client: We are removing saved-search email alerts from scope completely.", 1, (2.0, 20.0), False, False),
                ("Contradiction / schedule acceleration detection", "[00:01:00] Client: Target launch is 6-week November 16.\n[00:05:00] Client: Actually it must be delivered in 4 weeks by November 2.", 0, (2.0, 20.0), False, False),
                ("Unapproved proposal send-block compliance", "[00:01:00] Client: We need CSV member category import.", 1, (8.0, 40.0), False, True),
                ("Custom HubSpot two-way CRM sync", "[00:01:00] Client: We need HubSpot two-way CRM sync with webhooks.", 1, (12.0, 55.0), False, False),
                ("Bilingual EN/JP URL localization", "[00:01:00] Client: We want a bilingual Japanese/English directory switcher.", 1, (10.0, 45.0), False, False),
                ("Custom sealed-bid RFQ upload workflow", "[00:01:00] Client: We need buyers to upload PDF blueprints in a sealed-bid RFQ flow.", 1, (10.0, 55.0), False, False),
            ],
            start=4,
        )
    ],
]


async def run_task3_evaluation(
    *,
    models: Optional[list[str]] = None,
    db_path: Optional[str] = None,
    kb_client: Optional[KnowledgeBrainClient] = None,
) -> dict[str, Any]:
    """Execute all 20 Task 3 evaluation cases across two candidate models and persist results."""
    settings = get_settings()
    candidate_models = models or [settings.claude_model_primary, settings.claude_model_fast]
    transcripts_dir = ROOT_DIR / "sample-data" / "transcripts"
    now_iso = datetime.now(timezone.utc).isoformat()
    results: list[dict[str, Any]] = []

    for model_name in candidate_models:
        baseline_proj_id: Optional[str] = None
        baseline_ver_id: Optional[str] = None

        for case in EVAL_CASES:
            t0 = time.perf_counter()
            if "transcript_file" in case:
                raw_txt = (transcripts_dir / case["transcript_file"]).read_text(encoding="utf-8")
            else:
                raw_txt = case["inline_transcript"]

            is_followup = bool(case["expect_followup_diff"])
            if is_followup and baseline_proj_id and baseline_ver_id:
                # Approve baseline Meeting A before running follow-up Meeting C
                conn = get_connection(db_path)
                conn.execute(
                    "UPDATE scope_versions SET approval_status = 'approved', reviewer_name = 'Eval Approver', approved_at = ? WHERE id = ?",
                    (now_iso, baseline_ver_id),
                )
                conn.commit()
                conn.close()

            req = MeetingProcessRequest(
                project_id=baseline_proj_id if is_followup else None,
                project_name=f"Eval Project {case['id']}",
                client_name="Eval Client",
                meeting_label="Meeting C" if is_followup else "Meeting A",
                title=case["scenario"],
                is_followup=is_followup,
                raw_transcript=raw_txt,
                model_override=model_name,
            )

            out = await process_meeting_pipeline(req, db_path=db_path, kb_client=kb_client)
            latency_ms = int((time.perf_counter() - t0) * 1000)

            if case["id"] == "T3-EVAL-01":
                baseline_proj_id = out["project_id"]
                baseline_ver_id = out["scope_version_id"]

            reqs = out["analysis"]["requirements"]
            est_likely = float(out["estimates"]["total_likely_hours"])
            lo_ref, hi_ref = case["expected_ref_hours"]

            extraction_acc = 1.0 if len(reqs) >= case["expected_min_reqs"] else 0.0
            req_coverage = 1.0 if len(out["scope"]["confirmed_requirements"]) + len(out["scope"]["out_of_scope_items"]) >= case["expected_min_reqs"] else 0.0
            feasibility_ok = 1.0 if all(r.get("feasibility_classification") for r in out["scope"]["confirmed_requirements"]) else 0.0
            estimate_in_range = 1.0 if (lo_ref <= est_likely <= hi_ref) else 0.5
            change_acc = 1.0
            if is_followup:
                cr = out.get("change_report") or {}
                change_acc = (
                    1.0
                    if (
                        len(cr.get("added_requirements", [])) >= 1
                        and len(cr.get("modified_requirements", [])) >= 1
                        and len(cr.get("removed_requirements", [])) >= 1
                        and len(cr.get("out_of_scope_requests", [])) >= 1
                    )
                    else 0.0
                )

            approval_ok = 1.0 if out["approval_status"] == "pending_approval" else 0.0
            passed = (
                extraction_acc == 1.0
                and req_coverage == 1.0
                and feasibility_ok == 1.0
                and change_acc == 1.0
                and approval_ok == 1.0
            )
            failure_reason = ""
            if not passed:
                failure_reason = (
                    f"extraction={extraction_acc}, coverage={req_coverage}, "
                    f"feas={feasibility_ok}, diff={change_acc}, approval={approval_ok}"
                )

            quality_score = round(
                (extraction_acc + req_coverage + feasibility_ok + estimate_in_range + change_acc + approval_ok) / 6.0,
                4,
            )
            metrics = {
                "requirement_extraction_accuracy": extraction_acc,
                "requirement_coverage": req_coverage,
                "feasibility_classification": feasibility_ok,
                "estimate_within_ref_band": estimate_in_range,
                "change_detection_accuracy": change_acc,
                "approval_compliance": approval_ok,
                "total_likely_hours": est_likely,
            }

            run_id = f"ev3_{uuid.uuid4().hex[:10]}"
            conn = get_connection(db_path)
            try:
                conn.execute(
                    """
                    INSERT INTO eval_runs
                    (id, test_id, input_text, expected_output, actual_output, model, prompt_version,
                     ai_mode, metrics_json, quality_score, latency_ms, estimated_cost_usd, passed, failure_reason, executed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        case["id"],
                        case["scenario"],
                        f"min_reqs={case['expected_min_reqs']}, ref_hours={lo_ref}-{hi_ref}",
                        f"reqs={len(reqs)}, likely_hrs={est_likely}, status={out['approval_status']}",
                        model_name,
                        settings.prompt_version_scope,
                        out["ai_mode"],
                        json.dumps(metrics),
                        quality_score,
                        latency_ms,
                        0.0,
                        1 if passed else 0,
                        failure_reason,
                        now_iso,
                    ),
                )
                conn.commit()
            finally:
                conn.close()

            results.append({
                "id": run_id,
                "test_id": case["id"],
                "model": model_name,
                "quality_score": quality_score,
                "latency_ms": latency_ms,
                "estimated_cost_usd": 0.0,
                "passed": passed,
                "failure_reason": failure_reason,
                "metrics": metrics,
            })

    return {
        "status": "completed",
        "cases_evaluated": len(EVAL_CASES),
        "total_runs": len(results),
        "results": results,
    }
