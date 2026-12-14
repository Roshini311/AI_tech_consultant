"""Agent 4: Estimation Agent — 7-phase engineering task breakdown with Low/Likely/High bounds."""

from typing import Any, Optional
from app.schemas import EstimationOutput, ScopeOfWork, TaskEstimate
from .claude_helper import call_claude_json


# Baseline engineering effort bounds (hours) grounded by feasibility classification
EFFORT_TABLE = {
    "existing_configuration": {
        "design": (1.0, 2.0, 3.0),
        "backend": (1.0, 2.0, 4.0),
        "frontend": (1.5, 3.0, 5.0),
        "integrations": (0.5, 1.0, 2.0),
        "testing": (1.5, 2.5, 4.0),
    },
    "existing_feature_with_limitations": {
        "design": (2.0, 3.5, 5.0),
        "backend": (4.0, 7.0, 11.0),
        "frontend": (4.0, 6.5, 10.0),
        "integrations": (2.0, 4.0, 7.0),
        "testing": (2.5, 4.0, 6.5),
    },
    "potential_custom_development": {
        "design": (3.0, 5.0, 8.0),
        "backend": (8.0, 14.0, 22.0),
        "frontend": (6.0, 10.0, 16.0),
        "integrations": (4.0, 7.0, 12.0),
        "testing": (4.0, 6.0, 10.0),
    },
    "needs_clarification": {
        "design": (2.5, 4.5, 8.0),
        "backend": (5.0, 9.0, 16.0),
        "frontend": (4.0, 7.5, 14.0),
        "integrations": (2.0, 4.5, 9.0),
        "testing": (2.5, 4.5, 8.0),
    },
}


def _build_estimates_deterministic(scope: ScopeOfWork) -> EstimationOutput:
    tasks: list[TaskEstimate] = []
    idx = 0

    for req in scope.confirmed_requirements:
        feas = req.feasibility_classification or "needs_clarification"
        bounds = EFFORT_TABLE.get(feas, EFFORT_TABLE["needs_clarification"])
        uncertainty = "low" if feas == "existing_configuration" else "high" if feas in ("needs_clarification", "potential_custom_development") else "medium"
        req_lower = f"{req.title} {req.description}".lower()

        # 1. Requirements & technical design
        idx += 1
        lo, li, hi = bounds["design"]
        tasks.append(TaskEstimate(
            task_id=f"TSK-{idx:03d}",
            requirement_id=req.id,
            phase="requirements_and_technical_design",
            title=f"Technical design & schema check for {req.id}",
            low_hours=lo,
            likely_hours=li,
            high_hours=hi,
            reasoning=f"Feasibility is '{feas}'; includes verifying existing BD hooks/widgets.",
            assumptions=["Client confirms open questions before sprint start."],
            dependencies=req.dependencies,
            uncertainty=uncertainty,
        ))

        # 2. Backend implementation
        idx += 1
        lo, li, hi = bounds["backend"]
        tasks.append(TaskEstimate(
            task_id=f"TSK-{idx:03d}",
            requirement_id=req.id,
            phase="backend_implementation",
            title=f"Backend/admin configuration & logic for {req.title[:48]}",
            low_hours=lo,
            likely_hours=li,
            high_hours=hi,
            reasoning=f"Derived from '{feas}' classification and data/query complexity.",
            assumptions=["Existing Brilliant Directories database schema remains compatible."],
            dependencies=[f"TSK-{idx-1:03d}"],
            uncertainty=uncertainty,
        ))

        # 3. Frontend implementation
        idx += 1
        lo, li, hi = bounds["frontend"]
        tasks.append(TaskEstimate(
            task_id=f"TSK-{idx:03d}",
            requirement_id=req.id,
            phase="frontend_implementation",
            title=f"Frontend UI & responsive layout for {req.title[:48]}",
            low_hours=lo,
            likely_hours=li,
            high_hours=hi,
            reasoning="Includes responsive desktop/375px mobile styling and form validation.",
            assumptions=["Client provides brand assets on schedule."],
            dependencies=[f"TSK-{idx-2:03d}"],
            uncertainty=uncertainty,
        ))

        # 4. Integrations (when API, Stripe, Maps, Webhook, or email sync involved)
        if any(k in req_lower for k in ("stripe", "maps", "webhook", "api", "email", "postal", "autocomplete", "pdf")):
            idx += 1
            lo, li, hi = bounds["integrations"]
            tasks.append(TaskEstimate(
                task_id=f"TSK-{idx:03d}",
                requirement_id=req.id,
                phase="integrations",
                title=f"External API/webhook integration for {req.id}",
                low_hours=lo,
                likely_hours=li,
                high_hours=hi,
                reasoning="Covers external credentials, error retries, and sandbox testing.",
                assumptions=["Third-party sandbox/live API keys supplied by client."],
                dependencies=[f"TSK-{idx-2:03d}"],
                uncertainty="high" if feas == "needs_clarification" else "medium",
            ))

        # 5. Testing
        idx += 1
        lo, li, hi = bounds["testing"]
        tasks.append(TaskEstimate(
            task_id=f"TSK-{idx:03d}",
            requirement_id=req.id,
            phase="testing",
            title=f"QA & acceptance testing for {req.id}",
            low_hours=lo,
            likely_hours=li,
            high_hours=hi,
            reasoning="Covers functional acceptance criteria and mobile/checkout regression.",
            assumptions=["Staging environment mirrors production configuration."],
            dependencies=[f"TSK-{idx-1:03d}"],
            uncertainty=uncertainty,
        ))

        req.estimate_status = "estimated"

    # Project-wide Deployment & Documentation phases
    idx += 1
    tasks.append(TaskEstimate(
        task_id=f"TSK-{idx:03d}",
        requirement_id="PROJECT",
        phase="deployment",
        title="Staging UAT, production deployment & smoke verification",
        low_hours=3.0,
        likely_hours=5.0,
        high_hours=8.0,
        reasoning="Includes pre-launch backup, cutover checklist, and live smoke checks.",
        assumptions=["Zero-downtime release window approved by client."],
        dependencies=[],
        uncertainty="low",
    ))

    idx += 1
    tasks.append(TaskEstimate(
        task_id=f"TSK-{idx:03d}",
        requirement_id="PROJECT",
        phase="documentation",
        title="Admin handover guide & configuration runbook",
        low_hours=2.0,
        likely_hours=3.5,
        high_hours=5.0,
        reasoning="Documents updated settings, webhook endpoints, and rollback notes.",
        assumptions=["Delivered alongside staging sign-off."],
        dependencies=[f"TSK-{idx-1:03d}"],
        uncertainty="low",
    ))

    total_low = round(sum(t.low_hours for t in tasks), 1)
    total_likely = round(sum(t.likely_hours for t in tasks), 1)
    total_high = round(sum(t.high_hours for t in tasks), 1)

    notes = [
        "All estimates represent low/likely/high engineering bounds subject to human review.",
        "Requirements marked 'needs_clarification' carry wider high-bound contingency.",
    ]
    return EstimationOutput(
        tasks=tasks,
        total_low_hours=total_low,
        total_likely_hours=total_likely,
        total_high_hours=total_high,
        estimation_notes=notes,
    )


async def run_estimation_agent(
    *,
    scope: ScopeOfWork,
    model_override: Optional[str] = None,
) -> tuple[EstimationOutput, dict[str, Any]]:
    estimates = _build_estimates_deterministic(scope)

    # Optionally enrich reasoning in live mode while preserving 7-phase coverage & numeric bounds
    _, tel = await call_claude_json(
        system_prompt=(
            "You are Agent 4 (Estimation Agent). Review the task breakdown and add concise estimation_notes "
            "highlighting major uncertainty drivers without inventing false precision. Return JSON: {\"estimation_notes\": [string]}."
        ),
        user_prompt=f"Totals: {estimates.total_low_hours}-{estimates.total_likely_hours}-{estimates.total_high_hours} hrs across {len(estimates.tasks)} tasks.",
        model_override=model_override,
        max_tokens=400,
    )
    return estimates, {
        "agent": "agent4_estimation_agent",
        "tasks_estimated": len(estimates.tasks),
        "total_likely_hours": estimates.total_likely_hours,
        "input_tokens": tel.get("input_tokens", 0),
        "output_tokens": tel.get("output_tokens", 0),
    }
