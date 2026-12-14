"""Typed Pydantic schemas for Task 1: Knowledge Brain REST API."""

from typing import Literal, Optional
from pydantic import BaseModel, Field


class CitationItem(BaseModel):
    article_id: str
    title: str
    url: str
    section_heading: str = ""
    score: float = 0.0
    source_type: Literal["documentation", "expert_knowledge"] = "documentation"


class ImageReference(BaseModel):
    image_id: str
    image_url: str
    local_path: str = ""
    alt_text: str = ""
    section_heading: str = ""


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=12)
    retrieval_mode: Literal["hybrid", "semantic", "keyword"] = "hybrid"
    auto_escalate: bool = True
    model_override: Optional[str] = None


class QueryResponse(BaseModel):
    query_id: str
    question: str
    answer: str
    answer_status: Literal["answered", "partial", "insufficient_evidence", "error"]
    source_article_titles: list[str]
    source_urls: list[str]
    citations: list[CitationItem]
    relevant_image_references: list[ImageReference]
    confidence: Optional[float] = Field(
        default=None,
        description="Calibrated confidence (0.0-1.0) when grounded evidence is strong; null when insufficient.",
    )
    human_assistance_required: bool
    escalation_id: Optional[str] = None
    escalation_reason: str = ""
    ai_mode: Literal["live", "mock"]
    model_used: str
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0


class IngestionRunRequest(BaseModel):
    limit: Optional[int] = Field(default=15, ge=0, le=5000)
    resume_run_id: Optional[str] = None
    retry_failed_only: bool = False
    trigger_type: Literal["manual", "scheduled", "resume"] = "manual"


class EscalationCreateRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=2000)
    context: str = ""
    escalation_reason: str = Field(..., min_length=3, max_length=1000)
    retrieved_evidence: list[dict] = Field(default_factory=list)


class EscalationResolveRequest(BaseModel):
    reviewer_name: str = Field(..., min_length=2, max_length=120)
    approved_answer: str = Field(..., min_length=5, max_length=8000)
    scope_note: str = Field(
        default="Applies specifically to this escalated scenario; verify against latest product release before generalizing.",
        max_length=500,
    )
    action: Literal["resolve", "dismiss"] = "resolve"
