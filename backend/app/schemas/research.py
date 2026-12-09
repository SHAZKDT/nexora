"""Read models for research results. Writing them is Phase 5; the shapes are fixed now."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ConfidenceLevel

FindingKind = Literal["fact", "inference", "hypothesis", "unknown"]


class EvidenceRef(BaseModel):
    source_document_id: uuid.UUID | None = None
    source_url: str | None = None
    # Exact text from the source that supports the finding.
    quote: str | None = None


class Finding(BaseModel):
    """One research finding with its evidence.

    fact: stated in a source (quote required). inference: reasoned from cited facts.
    hypothesis: plausible but unconfirmed. unknown: not enough evidence.
    """

    value: str
    kind: FindingKind
    evidence: list[EvidenceRef] = Field(default_factory=list)


class CompanyResearchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    research_job_id: uuid.UUID | None
    research_summary: str | None
    business_model: str | None
    products_and_services: list[Finding] | None
    industries_served: list[Finding] | None
    locations: list[Finding] | None
    technologies: list[Finding] | None
    operational_signals: list[Finding] | None
    growth_signals: list[Finding] | None
    research_confidence: ConfidenceLevel
    evidence_references: list[EvidenceRef] | None
    model_name: str | None
    prompt_version: str | None
    created_at: datetime


class CompanyResearchPage(BaseModel):
    company_id: uuid.UUID
    # Newest first; empty until research runs (Phase 5).
    items: list[CompanyResearchRead]
    total: int
    limit: int
    offset: int
