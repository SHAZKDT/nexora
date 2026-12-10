"""API models for AI research results and research jobs."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field

from app.models.enums import ConfidenceLevel, JobStatus

Verification = Literal["verified", "partial", "not_found", "unknown_source"]


class EvidenceRecord(BaseModel):
    """One claim with the website excerpt that supports it.

    verification is computed by the software, not the model: "verified" means the excerpt was
    found in the cited page, "partial" that most of its words were, "not_found" that it was not
    (treat the claim as unconfirmed), "unknown_source" that the cited URL was not a provided source.
    """

    claim: str
    source_url: str | None = None
    source_document_id: uuid.UUID | None = None
    supporting_excerpt: str | None = None
    evidence_type: Literal["direct_fact", "inference"] | None = None
    confidence: float | None = None
    verification: Verification | None = None


class CompanyResearchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    research_job_id: uuid.UUID | None
    company_summary: str | None = Field(validation_alias=AliasChoices("company_summary", "research_summary"))
    business_model: str | None
    products_and_services: list[str] | None
    industries_served: list[str] | None
    customer_segments: list[str] | None
    locations: list[str] | None
    technologies: list[str] | None
    operational_signals: list[str] | None
    growth_signals: list[str] | None
    expansion_signals: list[str] | None
    hiring_signals: list[str] | None
    digital_transformation_signals: list[str] | None
    potential_challenges: list[str] | None
    unknown_information: list[str] | None
    research_confidence: ConfidenceLevel
    confidence_score: float | None
    evidence_references: list[EvidenceRecord] | None
    source_document_ids: list[uuid.UUID] | None
    ai_provider: str | None
    model_name: str | None
    prompt_version: str | None
    duration_ms: int | None
    prompt_tokens: int | None
    completion_tokens: int | None
    created_at: datetime


class CompanyResearchPage(BaseModel):
    company_id: uuid.UUID
    # Newest first.
    items: list[CompanyResearchRead]
    total: int
    limit: int
    offset: int


class ResearchCompanyRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_name: str


class ResearchJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company: ResearchCompanyRef
    status: JobStatus
    kind: str
    trigger: str
    crawl_job_id: uuid.UUID | None
    ai_provider: str | None
    model_name: str | None
    prompt_version: str | None
    input_hash: str | None
    source_count: int | None
    input_chars: int | None
    attempts: int
    duration_ms: int | None
    prompt_tokens: int | None
    completion_tokens: int | None
    reused_result: bool
    warnings: list[dict] | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ResearchJobPage(BaseModel):
    items: list[ResearchJobRead]
    total: int
    limit: int
    offset: int
