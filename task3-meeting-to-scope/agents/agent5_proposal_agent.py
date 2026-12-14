"""Agent 5: Proposal & Review Agent — compiles client-ready proposal aligned with scope & estimates."""

from typing import Any, Optional
from app.schemas import ClientProposal, EstimationOutput, ScopeOfWork, TranscriptAnalysisOutput
from .claude_helper import call_claude_json


def _build_proposal_deterministic(
    project_name: str,
    client_name: str,
    analysis: TranscriptAnalysisOutput,
    scope: ScopeOfWork,
    estimates: EstimationOutput,
) -> ClientProposal:
    timeline_str = analysis.target_delivery_date or "Target delivery window to be confirmed upon baseline approval"
    return ClientProposal(
        executive_summary=(
            f"Prepared for {client_name} ({project_name}). This proposal covers {len(scope.confirmed_requirements)} "
            f"validated requirements with an estimated effort of {estimates.total_low_hours}–{estimates.total_high_hours} hours "
            f"(most likely: {estimates.total_likely_hours} hours). All items are pending formal human review prior to client release."
        ),
        client_problem=(
            f"{client_name} requires targeted platform enhancements to improve usability, conversion, and operational automation "
            f"while preserving existing Brilliant Directories site stability."
        ),
        proposed_solution=(
            "Leverage native Brilliant Directories configuration first wherever verified by Knowledge Brain documentation, "
            "combined with modular frontend/backend extensions and thorough staging QA."
        ),
        scope_summary=[f"{r.id}: {r.title} [{r.priority} | {r.feasibility_classification}]" for r in scope.confirmed_requirements],
        deliverables=scope.deliverables,
        timeline_and_milestones=[
            f"Milestone 1 (Week 1): Technical design, open-question resolution & staging setup",
            f"Milestone 2 (Weeks 2–3): Core configuration, integrations & frontend implementation",
            f"Milestone 3 (Final Week): QA regression, client UAT & production cutover ({timeline_str})",
        ],
        estimated_effort_summary=(
            f"Low: {estimates.total_low_hours} hrs | Most Likely: {estimates.total_likely_hours} hrs | "
            f"High: {estimates.total_high_hours} hrs across {len(estimates.tasks)} engineering tasks."
        ),
        pricing_assumptions=[
            "Final commercial pricing is calculated by multiplying approved hours by the agreed blended consulting rate.",
            "Any out-of-scope additions or timeline compressions require a signed change order.",
        ],
        client_responsibilities=scope.client_responsibilities,
        exclusions=scope.exclusions + scope.out_of_scope_items,
        dependencies=scope.dependencies,
        risks=scope.risks,
        open_questions=scope.open_questions,
        approval_and_next_steps=[
            "1. Internal technical lead reviews assumptions, open questions, and hour bounds.",
            "2. Approve baseline in the Meeting-to-Scope dashboard before sending to the client.",
            "3. Client confirms open questions and signs off to initiate Sprint 1.",
        ],
    )


async def run_proposal_agent(
    *,
    project_name: str,
    client_name: str,
    analysis: TranscriptAnalysisOutput,
    scope: ScopeOfWork,
    estimates: EstimationOutput,
    model_override: Optional[str] = None,
) -> tuple[ClientProposal, dict[str, Any]]:
    proposal = _build_proposal_deterministic(project_name, client_name, analysis, scope, estimates)

    parsed, tel = await call_claude_json(
        system_prompt=(
            "You are Agent 5 (Proposal & Review Agent). Polish executive_summary, client_problem, and proposed_solution "
            "so they strictly match the provided confirmed requirements and hour totals without adding promises. "
            "Return JSON with keys: executive_summary, client_problem, proposed_solution."
        ),
        user_prompt=f"Project: {project_name} for {client_name}\nScope count: {len(scope.confirmed_requirements)}\nEffort: {proposal.estimated_effort_summary}",
        model_override=model_override,
        max_tokens=700,
    )
    if isinstance(parsed, dict):
        for k in ("executive_summary", "client_problem", "proposed_solution"):
            if parsed.get(k):
                setattr(proposal, k, str(parsed[k]))

    return proposal, {
        "agent": "agent5_proposal_agent",
        "input_tokens": tel.get("input_tokens", 0),
        "output_tokens": tel.get("output_tokens", 0),
    }
