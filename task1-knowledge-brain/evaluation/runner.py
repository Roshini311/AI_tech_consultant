"""Task 1 evaluation runner comparing candidate models/configurations and persisting metrics."""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.config import ROOT_DIR, get_settings
from app.database import get_connection
from retrieval.rag import answer_question
from .dataset import seed_eval_dataset


def _load_pricing() -> dict[str, dict[str, float]]:
    pricing_path = ROOT_DIR / "shared" / "model-pricing.json"
    if pricing_path.exists():
        return json.loads(pricing_path.read_text(encoding="utf-8")).get("models", {})
    return {}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    pricing = _load_pricing()
    rates = pricing.get(model, {"input_per_1m": 3.0, "output_per_1m": 15.0})
    cost = (input_tokens / 1_000_000) * rates["input_per_1m"] + (
        output_tokens / 1_000_000
    ) * rates["output_per_1m"]
    return round(cost, 6)


async def run_task1_evaluation(
    *,
    models: Optional[list[str]] = None,
    prompt_version: str = "v1.0.0",
    db_path: Optional[str] = None,
) -> dict[str, Any]:
    """Run all Task 1 evaluation cases across candidate models and store detailed results."""
    settings = get_settings()
    seed_eval_dataset(db_path)
    candidate_models = models or [settings.claude_model_primary, settings.claude_model_fast]

    conn = get_connection(db_path)
    try:
        items = [
            dict(r)
            for r in conn.execute("SELECT * FROM eval_dataset_items ORDER BY id ASC").fetchall()
        ]
        # Compute ingestion reliability from ingestion_runs
        run_stats = conn.execute(
            "SELECT COALESCE(SUM(processed_count), 0) AS proc, COALESCE(SUM(failed_count), 0) AS fail FROM ingestion_runs"
        ).fetchone()
        proc_total = int(run_stats["proc"] or 0)
        fail_total = int(run_stats["fail"] or 0)
        ingestion_reliability = (
            round((proc_total - fail_total) / proc_total, 4) if proc_total > 0 else 1.0
        )
    finally:
        conn.close()

    all_results: list[dict[str, Any]] = []
    now_iso = datetime.now(timezone.utc).isoformat()

    for model_name in candidate_models:
        # Use hybrid vs semantic contrast if running in mock mode with two configs, while recording exact model name
        retrieval_mode = "hybrid" if model_name == candidate_models[0] else "semantic"

        for item in items:
            expected_kws = json.loads(item["expected_keywords_json"] or "[]")
            should_abstain = bool(item["should_abstain"])
            requires_image = bool(item["requires_image"])

            resp = await answer_question(
                question=item["question"],
                top_k=5,
                retrieval_mode=retrieval_mode,
                auto_escalate=False,  # don't pollute live escalations during eval benchmark
                model_override=model_name,
                db_path=db_path,
            )

            answer_lower = resp["answer"].lower()
            abstained = resp["answer_status"] == "insufficient_evidence"

            if should_abstain:
                abstention_quality = 1.0 if abstained else 0.0
                retrieval_relevance = 1.0 if abstained else 0.0
                factual_correctness = 1.0 if abstained else 0.0
                citation_correctness = 1.0 if not resp["source_urls"] else 0.0
                image_understanding = 1.0
                passed = abstained
                failure_reason = "" if passed else "Failed to abstain on unsupported/injection query."
            else:
                abstention_quality = 1.0 if not abstained else 0.0
                kw_hits = sum(1 for kw in expected_kws if kw.lower() in answer_lower)
                factual_correctness = round(kw_hits / max(len(expected_kws), 1), 4) if not abstained else 0.0
                retrieval_relevance = 1.0 if resp["citations"] else 0.0
                citation_correctness = 1.0 if resp["source_urls"] else 0.0
                if requires_image:
                    image_understanding = 1.0 if (resp["relevant_image_references"] or kw_hits > 0) else 0.0
                else:
                    image_understanding = 1.0
                passed = (not abstained) and factual_correctness >= 0.5 and citation_correctness == 1.0
                if not passed:
                    failure_reason = (
                        "Abstained unexpectedly (missing article in index or weak match)."
                        if abstained
                        else f"Missing expected keywords ({expected_kws}) or citations."
                    )
                else:
                    failure_reason = ""

            quality_score = round(
                (
                    retrieval_relevance
                    + factual_correctness
                    + citation_correctness
                    + abstention_quality
                    + image_understanding
                )
                / 5.0,
                4,
            )
            cost_usd = estimate_cost_usd(model_name, resp["input_tokens"], resp["output_tokens"])
            metrics = {
                "retrieval_relevance": retrieval_relevance,
                "factual_correctness": factual_correctness,
                "citation_correctness": citation_correctness,
                "abstention_quality": abstention_quality,
                "image_understanding": image_understanding,
                "ingestion_reliability": ingestion_reliability,
                "retrieval_mode": retrieval_mode,
            }

            run_record = {
                "id": f"evr_{uuid.uuid4().hex[:12]}",
                "test_id": item["id"],
                "input_text": item["question"],
                "expected_output": item["expected_behavior"],
                "actual_output": resp["answer"][:600],
                "model": model_name,
                "prompt_version": prompt_version,
                "ai_mode": resp["ai_mode"],
                "metrics": metrics,
                "quality_score": quality_score,
                "latency_ms": resp["latency_ms"],
                "estimated_cost_usd": cost_usd,
                "passed": passed,
                "failure_reason": failure_reason,
                "executed_at": now_iso,
            }
            all_results.append(run_record)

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
                        run_record["id"],
                        run_record["test_id"],
                        run_record["input_text"],
                        run_record["expected_output"],
                        run_record["actual_output"],
                        run_record["model"],
                        run_record["prompt_version"],
                        run_record["ai_mode"],
                        json.dumps(metrics),
                        run_record["quality_score"],
                        run_record["latency_ms"],
                        run_record["estimated_cost_usd"],
                        1 if passed else 0,
                        failure_reason,
                        now_iso,
                    ),
                )
                conn.commit()
            finally:
                conn.close()

    # Summarize per model
    by_model: dict[str, Any] = {}
    for model_name in candidate_models:
        sub = [r for r in all_results if r["model"] == model_name]
        if not sub:
            continue
        by_model[model_name] = {
            "total_cases": len(sub),
            "passed": sum(1 for r in sub if r["passed"]),
            "pass_rate": round(sum(1 for r in sub if r["passed"]) / len(sub), 4),
            "avg_quality": round(sum(r["quality_score"] for r in sub) / len(sub), 4),
            "avg_latency_ms": round(sum(r["latency_ms"] for r in sub) / len(sub), 1),
            "total_estimated_cost_usd": round(sum(r["estimated_cost_usd"] for r in sub), 6),
        }

    return {
        "status": "completed",
        "total_runs": len(all_results),
        "by_model": by_model,
        "results": all_results,
    }
