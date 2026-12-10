import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.models.enums import ConfidenceLevel, Priority, ProblemBasis, RejectionReason, ReviewStatus
from app.schemas.research import ResearchJobRead


class OpportunityCompany(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_name: str
    primary_domain: str | None
    country: str | None
    industry: str | None


class EvidenceRecord(BaseModel):
    evidence_id: str | None = None
    claim: str
    source_url: str
    source_document_id: str | None = None
    supporting_excerpt: str
    evidence_type: str
    verification: str


class OpportunityRead(BaseModel):
    """An opportunity hypothesis. Scores are computed in Python; text comes from the local model
    (or from the salesperson after an edit)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    company: OpportunityCompany
    opportunity_title: str
    matched_product_or_service: str | None = Field(validation_alias="product_name")
    product_and_service_id: uuid.UUID | None
    business_problem: str | None
    problem_basis: ProblemBasis
    evidence_of_problem: list[EvidenceRecord] = Field(validation_alias="evidence")
    proposed_solution: str | None
    expected_business_outcome: str | None
    supporting_source_urls: list[str]
    confidence: ConfidenceLevel
    confidence_score: float | None
    priority: Priority
    priority_score: float | None
    score_details: dict | None
    assumptions: list[str]
    missing_information: list[str]
    suggested_sales_questions: list[str]
    review_status: ReviewStatus
    rejection_reason: RejectionReason | None
    review_notes: str | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    edited_by: str | None
    edited_at: datetime | None
    ai_original: dict | None
    company_research_id: uuid.UUID | None
    discovery_job_id: uuid.UUID | None
    created_at: datetime

    @field_validator(
        "evidence_of_problem",
        "supporting_source_urls",
        "assumptions",
        "missing_information",
        "suggested_sales_questions",
        mode="before",
    )
    @classmethod
    def _lists(cls, value: object) -> object:
        return value or []


class OpportunityTable(BaseModel):
    items: list[OpportunityRead]
    total: int
    limit: int
    offset: int
    status_counts: dict[str, int]


class CompanyOpportunities(BaseModel):
    items: list[OpportunityRead]
    latest_job: ResearchJobRead | None
    can_discover: bool
    reason: str | None = None


Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)]


class OpportunityUpdate(BaseModel):
    """Salesperson edits. The model's original wording is kept in ai_original."""

    model_config = ConfigDict(extra="forbid")

    opportunity_title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=255)] | None = (
        None
    )
    business_problem: Text | None = None
    problem_basis: ProblemBasis | None = None
    proposed_solution: Text | None = None
    expected_business_outcome: Text | None = None
    assumptions: Annotated[list[Line], Field(max_length=20)] | None = None
    missing_information: Annotated[list[Line], Field(max_length=20)] | None = None
    suggested_sales_questions: Annotated[list[Line], Field(max_length=20)] | None = None


class OpportunityReview(BaseModel):
    status: Literal["accepted", "rejected", "needs_more_info", "pending_review"]
    rejection_reason: RejectionReason | None = None
    notes: Annotated[str | None, Field(max_length=2000)] = None
