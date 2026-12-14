"""Agent 3: Scope Agent — produces confirmed Scope of Work, exclusions, assumptions, and criteria."""

from typing import Any, Optional
from app.schemas import ExtractedRequirement, ScopeOfWork, TranscriptAnalysisOutput
from .claude_helper import call_claude_json


def _build_scope_deterministic(
    project_name: str,
    analysis: TranscriptAnalysisOutput,
    feasible_reqs: list[ExtractedRequirement],
) -> ScopeOfWork:
    confirmed: list[ExtractedRequirement] = []
    out_of_scope: list[str] = []
    acceptance: list[str] = []

    for req in feasible_reqs:
        req_copy = req.model_copy()
        if req_copy.change_intent == "out_of_scope":
            req_copy.status = "out_of_scope"
            out_of_scope.append(f"{req_copy.id}: {req_copy.title} ({req_copy.source_passage[:120]})")
            continue
        if req_copy.change_intent == "remove":
            req_copy.status = "removed"
            continue

        req_copy.status = "confirmed"
        ac = f"{req_copy.id} verified: {req_copy.title} works as specified without breaking existing directory URLs."
        if not req_copy.acceptance_criteria:
            req_copy.acceptance_criteria = [ac]
        acceptance.append(ac)
        confirmed.append(req_copy)

    deliverables = [f"Configured/implemented deliverable for {r.id}: {r.title}" for r in confirmed]
    deliverables.append("Staging UAT deployment, QA verification checklist, and release documentation")

    assumptions = [
        "All estimates and scope boundaries require human consultant review before client sign-off.",
        "Changes will be deployed first to a staging environment before production cutover.",
    ]
    if any(r.feasibility_classification == "needs_clarification" for r in confirmed):
        assumptions.append("Items flagged 'needs_clarification' require technical discovery confirmation prior to final fixed pricing.")

    dependencies = [
        "Client-supplied API keys, brand assets, and timely staging sign-off.",
        "Task 1 Knowledge Brain documentation verification for Brilliant Directories configuration options.",
    ]
    for r in confirmed:
        if r.dependencies:
            dependencies.extend(r.dependencies)

    client_resp = [
        "Provide staging/admin credentials and required third-party API keys (e.g., Stripe, Google Maps).",
        "Designate a single product owner for UAT acceptance within 3 business days of staging delivery.",
    ]
    risks = list(analysis.contradictions)
    if any(r.feasibility_classification == "needs_clarification" for r in confirmed):
        risks.append("Incomplete documentation for one or more requirements may shift custom engineering hours.")
    if analysis.target_delivery_date:
        risks.append(f"Schedule constraint noted: {analysis.target_delivery_date}")

    return ScopeOfWork(
        project_objectives=[
            f"Deliver validated improvements for {project_name} aligned with client discovery commitments.",
            "Maximize native Brilliant Directories configuration before introducing custom code.",
        ],
        confirmed_requirements=confirmed,
        out_of_scope_items=out_of_scope or ["Native mobile app store builds or unrelated third-party migrations not explicitly approved."],
        deliverables=deliverables,
        exclusions=[
            "Ongoing post-launch managed hosting or content data entry unless separately contracted.",
            "Unverified third-party ERP integrations without documented API credentials.",
        ],
        assumptions=assumptions,
        dependencies=list(dict.fromkeys(dependencies)),
        acceptance_criteria=acceptance,
        client_responsibilities=client_resp,
        open_questions=analysis.missing_information or ["Confirm final staging UAT sign-off contact."],
        risks=risks or ["Standard integration and QA regression risks."],
    )


async def run_scope_agent(
    *,
    project_name: str,
    analysis: TranscriptAnalysisOutput,
    feasible_reqs: list[ExtractedRequirement],
    model_override: Optional[str] = None,
) -> tuple[ScopeOfWork, dict[str, Any]]:
    scope = _build_scope_deterministic(project_name, analysis, feasible_reqs)

    parsed, tel = await call_claude_json(
        system_prompt=(
            "You are Agent 3 (Scope Agent). Refine project_objectives, deliverables, exclusions, assumptions, "
            "dependencies, client_responsibilities, open_questions, and risks based strictly on the extracted requirements "
            "and feasibility checks. Do NOT invent confirmed requirements. Return JSON with those list keys."
        ),
        user_prompt=f"Project: {project_name}\nRequirements: {[r.model_dump() for r in scope.confirmed_requirements]}\nOpen info: {analysis.missing_information}",
        model_override=model_override,
        max_tokens=1500,
    )
    if isinstance(parsed, dict):
        for field in (
            "project_objectives",
            "deliverables",
            "exclusions",
            "assumptions",
            "dependencies",
            "client_responsibilities",
            "open_questions",
            "risks",
        ):
            val = parsed.get(field)
            if isinstance(val, list) and val:
                setattr(scope, field, [str(x) for x in val])

    return scope, {
        "agent": "agent3_scope_agent",
        "confirmed_count": len(scope.confirmed_requirements),
        "out_of_scope_count": len(scope.out_of_scope_items),
        "input_tokens": tel.get("input_tokens", 0),
        "output_tokens": tel.get("output_tokens", 0),
    }
