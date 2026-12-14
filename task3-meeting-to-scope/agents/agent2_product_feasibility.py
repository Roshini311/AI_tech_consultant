"""Agent 2: Product Feasibility Agent — queries Task 1 Knowledge Brain REST API."""

from typing import Any, Optional
from app.kb_client import KnowledgeBrainClient
from app.schemas import ExtractedRequirement
from .claude_helper import call_claude_json


def _classify_feasibility_from_kb(
    req: ExtractedRequirement,
    kb_resp: dict[str, Any],
) -> tuple[str, str, list[dict]]:
    """
    Classify requirement strictly from Task 1 Knowledge Brain evidence.
    Never assume missing documentation proves a feature does not exist -> return needs_clarification.
    """
    if req.change_intent in ("remove", "out_of_scope"):
        return "needs_clarification", "Requirement marked removed or out-of-scope.", []

    if not kb_resp.get("kb_reachable"):
        return (
            "needs_clarification",
            f"Knowledge Brain API unavailable ({kb_resp.get('error', 'unreachable')}); manual product verification required.",
            [],
        )

    status = kb_resp.get("answer_status", "insufficient_evidence")
    citations = kb_resp.get("citations") or []
    answer = str(kb_resp.get("answer") or "")
    desc_lower = f"{req.title} {req.description}".lower()

    if status == "insufficient_evidence" or not citations:
        # Never assume missing docs prove absence of feature
        if any(kw in desc_lower for kw in ("custom", "ai-assisted", "wcag", "stripe", "webhook", "multi-country", "pdf")):
            return (
                "needs_clarification",
                "Insufficient documentation returned by Knowledge Brain; cannot confirm native support without specialist verification (may require custom development).",
                [],
            )
        return (
            "needs_clarification",
            "Insufficient evidence in Knowledge Brain documentation; flagged for specialist clarification.",
            [],
        )

    # Knowledge Brain returned grounded documentation citations
    if any(kw in desc_lower for kw in ("ai-assisted", "custom", "multi-country", "wcag", "sidebar", "sticky", "pdf", "webhook")):
        return (
            "existing_feature_with_limitations",
            f"Related platform capability documented ({citations[0].get('title', 'Docs')}), but custom extension/configuration is likely needed: {answer[:280]}",
            citations[:3],
        )

    return (
        "existing_configuration",
        f"Supported via existing product configuration ({citations[0].get('title', 'Docs')}): {answer[:280]}",
        citations[:3],
    )


async def run_product_feasibility(
    *,
    requirements: list[ExtractedRequirement],
    kb_client: Optional[KnowledgeBrainClient] = None,
    model_override: Optional[str] = None,
) -> tuple[list[ExtractedRequirement], dict[str, Any]]:
    """Query Task 1 Knowledge Brain for every active requirement and classify product feasibility."""
    client = kb_client or KnowledgeBrainClient()
    kb_queries = 0
    kb_unavailable_count = 0
    insufficient_count = 0
    total_in = 0
    total_out = 0

    updated_reqs: list[ExtractedRequirement] = []
    for req in requirements:
        if req.change_intent in ("remove", "out_of_scope"):
            req_copy = req.model_copy()
            req_copy.feasibility_classification = "needs_clarification"
            req_copy.existing_product_solution = "Excluded/removed from active build scope."
            updated_reqs.append(req_copy)
            continue

        kb_queries += 1
        kb_resp = await client.query(f"{req.title}: {req.description}", top_k=4)
        if not kb_resp.get("kb_reachable"):
            kb_unavailable_count += 1
        elif kb_resp.get("answer_status") == "insufficient_evidence":
            insufficient_count += 1

        classification, solution_note, citations = _classify_feasibility_from_kb(req, kb_resp)

        # In live mode, let Claude refine classification using ONLY the KB response
        if kb_resp.get("kb_reachable") and kb_resp.get("answer_status") == "answered":
            parsed, tel = await call_claude_json(
                system_prompt=(
                    "You are Agent 2 (Product Feasibility Agent). Given a requirement and Task 1 Knowledge Brain output, "
                    "classify feasibility as one of: 'existing_configuration', 'existing_feature_with_limitations', "
                    "'potential_custom_development', or 'needs_clarification'. "
                    "Never assume missing documentation proves a feature does not exist. "
                    "Return JSON: {feasibility_classification, existing_product_solution}."
                ),
                user_prompt=f"Requirement: {req.title} - {req.description}\nKB Answer: {kb_resp.get('answer', '')}\nCitations: {citations}",
                model_override=model_override,
                max_tokens=450,
            )
            total_in += tel.get("input_tokens", 0)
            total_out += tel.get("output_tokens", 0)
            if isinstance(parsed, dict) and parsed.get("feasibility_classification") in (
                "existing_configuration",
                "existing_feature_with_limitations",
                "potential_custom_development",
                "needs_clarification",
            ):
                classification = parsed["feasibility_classification"]
                solution_note = str(parsed.get("existing_product_solution") or solution_note)

        req_copy = req.model_copy()
        req_copy.feasibility_classification = classification  # type: ignore[assignment]
        req_copy.existing_product_solution = solution_note
        req_copy.kb_citations = citations
        updated_reqs.append(req_copy)

    return updated_reqs, {
        "agent": "agent2_product_feasibility",
        "kb_queries": kb_queries,
        "kb_unavailable_count": kb_unavailable_count,
        "insufficient_evidence_count": insufficient_count,
        "input_tokens": total_in,
        "output_tokens": total_out,
    }
