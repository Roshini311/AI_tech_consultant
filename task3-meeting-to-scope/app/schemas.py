"""Structured Pydantic schemas for Task 3: Meeting to Scope."""

from typing import Literal, Optional
from pydantic import BaseModel, Field


FeasibilityType = Literal[
    "existing_configuration",
    "existing_feature_with_limitations",
    "potential_custom_development",
    "needs_clarification",
]


class TranscriptChunk(BaseModel):
    chunk_index: int
    start_timestamp: str = ""
    end_timestamp: str = ""
    speakers: list[str] = Field(default_factory=list)
    text: str


class ExtractedRequirement(BaseModel):
    id: str = Field(..., description="Stable requirement identifier, e.g. REQ-001")
    title: str
    description: str
    source_meeting: str
    source_passage: str
    speaker: str = ""
    timestamp_ref: str = ""
    origin_type: Literal["explicit", "ai_inferred"] = "explicit"
    status: Literal["proposed", "confirmed", "modified", "removed", "out_of_scope"] = "proposed"
    priority: Literal["high", "medium", "low"] = "medium"
    change_intent: Literal["keep_or_add", "modify", "remove", "out_of_scope"] = "keep_or_add"
    target_reference: str = ""
    feasibility_classification: Optional[FeasibilityType] = None
    existing_product_solution: str = ""
    kb_citations: list[dict] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    estimate_status: Literal["pending", "estimated", "needs_re_estimate"] = "pending"
    version: int = 1


class TranscriptAnalysisOutput(BaseModel):
    requirements: list[ExtractedRequirement]
    decisions: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    commitments: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    target_delivery_date: str = ""


class ScopeOfWork(BaseModel):
    project_objectives: list[str]
    confirmed_requirements: list[ExtractedRequirement]
    out_of_scope_items: list[str]
    deliverables: list[str]
    exclusions: list[str]
    assumptions: list[str]
    dependencies: list[str]
    acceptance_criteria: list[str]
    client_responsibilities: list[str]
    open_questions: list[str]
    risks: list[str]


class TaskEstimate(BaseModel):
    task_id: str
    requirement_id: str
    phase: Literal[
        "requirements_and_technical_design",
        "backend_implementation",
        "frontend_implementation",
        "integrations",
        "testing",
        "deployment",
        "documentation",
    ]
    title: str
    low_hours: float
    likely_hours: float
    high_hours: float
    reasoning: str
    assumptions: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    uncertainty: Literal["low", "medium", "high"] = "medium"


class EstimationOutput(BaseModel):
    tasks: list[TaskEstimate]
    total_low_hours: float
    total_likely_hours: float
    total_high_hours: float
    estimation_notes: list[str] = Field(default_factory=list)


class ClientProposal(BaseModel):
    executive_summary: str
    client_problem: str
    proposed_solution: str
    scope_summary: list[str]
    deliverables: list[str]
    timeline_and_milestones: list[str]
    estimated_effort_summary: str
    pricing_assumptions: list[str]
    client_responsibilities: list[str]
    exclusions: list[str]
    dependencies: list[str]
    risks: list[str]
    open_questions: list[str]
    approval_and_next_steps: list[str]


class ScopeChangeReport(BaseModel):
    baseline_version: int
    revised_version: int
    added_requirements: list[dict] = Field(default_factory=list)
    modified_requirements: list[dict] = Field(default_factory=list)
    removed_requirements: list[dict] = Field(default_factory=list)
    out_of_scope_requests: list[dict] = Field(default_factory=list)
    unresolved_conflicts: list[str] = Field(default_factory=list)
    timeline_change: str = ""
    hours_delta_likely: float = 0.0
    summary: str = ""


class MeetingProcessRequest(BaseModel):
    project_id: Optional[str] = None
    project_name: str = Field(default="New Client Project")
    client_name: str = Field(default="Client")
    meeting_label: str = Field(default="Meeting A")
    title: str = Field(..., min_length=3)
    meeting_date: str = ""
    is_followup: bool = False
    parent_meeting_id: Optional[str] = None
    raw_transcript: str = Field(..., min_length=20)
    model_override: Optional[str] = None


class ApprovalDecisionRequest(BaseModel):
    reviewer_name: str = Field(..., min_length=2)
    decision: Literal["approved", "rejected"]
    notes: str = ""
