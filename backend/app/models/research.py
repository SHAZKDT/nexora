"""Evidence and findings.

Findings must be traceable to SourceDocuments: CompanyResearch.evidence_references links each
claim to the page and the exact excerpt supporting it, and records whether that excerpt was found
in the page (see app.ai.research_service.verify_evidence).
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import JSONType, str_enum
from app.models.enums import (
    ConfidenceLevel,
    CrawlStatus,
    Priority,
    ProblemBasis,
    QualificationStatus,
    RejectionReason,
    ReviewStatus,
    SourceType,
)

if TYPE_CHECKING:
    from app.models.company import Company


class SourceDocument(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A piece of source material (usually one fetched web page) that findings cite as evidence."""

    __tablename__ = "source_documents"

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    crawl_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("crawl_jobs.id", ondelete="SET NULL"), index=True
    )
    source_url: Mapped[str | None] = mapped_column(String(2048))
    source_type: Mapped[SourceType] = mapped_column(str_enum(SourceType, "source_type"), nullable=False)
    page_title: Mapped[str | None] = mapped_column(String(1024))
    # Cleaned text (navigation/footer boilerplate removed). Untrusted: never executed or followed.
    extracted_text: Mapped[str | None] = mapped_column(Text)
    # SHA-256 of extracted_text; used to skip re-processing unchanged pages.
    content_hash: Mapped[str | None] = mapped_column(String(64))
    http_status: Mapped[int | None] = mapped_column(Integer)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    crawl_status: Mapped[CrawlStatus] = mapped_column(str_enum(CrawlStatus, "crawl_status"), nullable=False)
    # E.g. {"content_type": "text/html", "language": "en", "robots": "allowed", "char_count": 5231}.
    evidence_metadata: Mapped[dict | None] = mapped_column(JSONType)

    company: Mapped["Company"] = relationship(back_populates="source_documents")

    __table_args__ = (
        Index("ix_source_documents_company_id_content_hash", "company_id", "content_hash"),
        Index("ix_source_documents_source_url", "source_url"),
        Index("ix_source_documents_crawl_status", "crawl_status"),
    )


class CompanyResearch(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """One AI research result for a company. New runs add rows, so history is kept."""

    __tablename__ = "company_research"

    company_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    research_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("research_jobs.id", ondelete="SET NULL"), index=True
    )
    research_summary: Mapped[str | None] = mapped_column(Text)
    business_model: Mapped[str | None] = mapped_column(Text)
    # Lists of short statements; each should be backed by an entry in evidence_references.
    products_and_services: Mapped[list | None] = mapped_column(JSONType)
    industries_served: Mapped[list | None] = mapped_column(JSONType)
    customer_segments: Mapped[list | None] = mapped_column(JSONType)
    locations: Mapped[list | None] = mapped_column(JSONType)
    technologies: Mapped[list | None] = mapped_column(JSONType)
    operational_signals: Mapped[list | None] = mapped_column(JSONType)
    growth_signals: Mapped[list | None] = mapped_column(JSONType)
    expansion_signals: Mapped[list | None] = mapped_column(JSONType)
    hiring_signals: Mapped[list | None] = mapped_column(JSONType)
    digital_transformation_signals: Mapped[list | None] = mapped_column(JSONType)
    potential_challenges: Mapped[list | None] = mapped_column(JSONType)  # hypotheses
    unknown_information: Mapped[list | None] = mapped_column(JSONType)
    research_confidence: Mapped[ConfidenceLevel] = mapped_column(
        str_enum(ConfidenceLevel, "confidence_level"), default=ConfidenceLevel.UNKNOWN, nullable=False
    )
    confidence_score: Mapped[float | None] = mapped_column(Float)  # the model's own 0-1 estimate
    # [{"claim", "source_url", "source_document_id", "supporting_excerpt", "evidence_type"
    #   ("direct_fact" | "inference"), "confidence", "verification" ("verified" | "partial" |
    #   "not_found" | "unknown_source")}]
    evidence_references: Mapped[list | None] = mapped_column(JSONType)
    source_document_ids: Mapped[list | None] = mapped_column(JSONType)
    input_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    ai_provider: Mapped[str | None] = mapped_column(String(50))
    model_name: Mapped[str | None] = mapped_column(String(255))
    prompt_version: Mapped[str | None] = mapped_column(String(50))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)

    company: Mapped["Company"] = relationship(back_populates="research")

    __table_args__ = (Index("ix_company_research_company_id_created_at", "company_id", "created_at"),)


class LeadQualification(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Deterministic ICP scoring of a company against one ICP configuration version.

    Reproducible: input_hash covers the ICP version, the company's supplied facts, the research
    used and our product catalogue; the same hash always means the same result. is_current marks
    each company's latest qualification under the active ICP.
    """

    __tablename__ = "lead_qualifications"

    company_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    icp_configuration_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("icp_configurations.id", ondelete="SET NULL"), index=True
    )
    company_research_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("company_research.id", ondelete="SET NULL"), index=True
    )
    icp_score: Mapped[float | None] = mapped_column(Float)
    icp_version: Mapped[int | None] = mapped_column(Integer)
    qualification_status: Mapped[QualificationStatus] = mapped_column(
        str_enum(QualificationStatus, "qualification_status"), default=QualificationStatus.NEEDS_REVIEW, nullable=False
    )
    positive_signals: Mapped[list | None] = mapped_column(JSONType)
    negative_signals: Mapped[list | None] = mapped_column(JSONType)
    missing_information: Mapped[list | None] = mapped_column(JSONType)
    explanation: Mapped[str | None] = mapped_column(Text)
    # Per category: score, weight, status (scored/unknown/not_configured), explanation, evidence.
    score_breakdown: Mapped[list | None] = mapped_column(JSONType)
    disqualification_reasons: Mapped[list | None] = mapped_column(JSONType)
    signal_adjustments: Mapped[list | None] = mapped_column(JSONType)
    coverage: Mapped[float | None] = mapped_column(Float)
    input_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    engine_version: Mapped[str | None] = mapped_column(String(50))
    is_current: Mapped[bool] = mapped_column(default=True, nullable=False)

    company: Mapped["Company"] = relationship(back_populates="qualifications")

    __table_args__ = (
        CheckConstraint("icp_score IS NULL OR (icp_score >= 0 AND icp_score <= 100)", name="icp_score_range"),
        Index("ix_lead_qualifications_company_id_created_at", "company_id", "created_at"),
        Index("ix_lead_qualifications_qualification_status", "qualification_status"),
        Index("ix_lead_qualifications_icp_score", "icp_score"),
        Index("ix_lead_qualifications_current", "is_current", "icp_configuration_id"),
        CheckConstraint("coverage IS NULL OR (coverage >= 0 AND coverage <= 1)", name="coverage_range"),
    )


class Opportunity(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A sales opportunity hypothesis. Stays pending_review until a salesperson reviews it."""

    __tablename__ = "opportunities"

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    company_research_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("company_research.id", ondelete="SET NULL"), index=True
    )
    product_and_service_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("products_and_services.id", ondelete="SET NULL"), index=True
    )
    discovery_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("research_jobs.id", ondelete="SET NULL"), index=True
    )
    # Snapshot of the matched product's name (the catalogue entry may change or be removed later).
    product_name: Mapped[str | None] = mapped_column(String(255))
    opportunity_title: Mapped[str] = mapped_column(String(255), nullable=False)
    opportunity_description: Mapped[str | None] = mapped_column(Text)
    opportunity_category: Mapped[str | None] = mapped_column(String(100))
    business_problem: Mapped[str | None] = mapped_column(Text)
    problem_basis: Mapped[ProblemBasis] = mapped_column(
        str_enum(ProblemBasis, "problem_basis"), default=ProblemBasis.HYPOTHESIS, nullable=False
    )
    # The evidence of the problem: [{"claim", "source_url", "source_document_id", "supporting_excerpt",
    # "evidence_type", "verification"}], copied from the research evidence the model cited.
    evidence: Mapped[list | None] = mapped_column(JSONType)
    supporting_source_urls: Mapped[list | None] = mapped_column(JSONType)
    proposed_solution: Mapped[str | None] = mapped_column(Text)
    expected_business_outcome: Mapped[str | None] = mapped_column(Text)
    assumptions: Mapped[list | None] = mapped_column(JSONType)
    missing_information: Mapped[list | None] = mapped_column(JSONType)
    suggested_sales_questions: Mapped[list | None] = mapped_column(JSONType)
    confidence: Mapped[ConfidenceLevel] = mapped_column(
        str_enum(ConfidenceLevel, "confidence_level"), default=ConfidenceLevel.UNKNOWN, nullable=False
    )
    confidence_score: Mapped[float | None] = mapped_column(Float)  # 0-1, computed in Python
    priority: Mapped[Priority] = mapped_column(str_enum(Priority, "priority"), default=Priority.MEDIUM, nullable=False)
    priority_score: Mapped[float | None] = mapped_column(Float)  # 0-100, computed in Python
    # Which inputs produced the scores, for transparency.
    score_details: Mapped[dict | None] = mapped_column(JSONType)
    # Normalized product + problem, used to avoid suggesting the same opportunity twice.
    dedup_key: Mapped[str | None] = mapped_column(String(255), index=True)
    # False when a later discovery run replaced this (unreviewed) hypothesis.
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    # The model's original wording, kept when a salesperson edits the opportunity.
    ai_original: Mapped[dict | None] = mapped_column(JSONType)
    edited_by: Mapped[str | None] = mapped_column(String(255))
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[RejectionReason | None] = mapped_column(str_enum(RejectionReason, "rejection_reason"))
    reviewed_by: Mapped[str | None] = mapped_column(String(255))
    review_status: Mapped[ReviewStatus] = mapped_column(
        str_enum(ReviewStatus, "review_status"), default=ReviewStatus.PENDING_REVIEW, nullable=False
    )
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_notes: Mapped[str | None] = mapped_column(Text)

    company: Mapped["Company"] = relationship(back_populates="opportunities")

    __table_args__ = (
        Index("ix_opportunities_review_status", "review_status"),
        Index("ix_opportunities_priority", "priority"),
        Index("ix_opportunities_opportunity_category", "opportunity_category"),
        Index("ix_opportunities_active_priority", "is_active", "priority_score"),
        CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0 AND confidence_score <= 1)",
            name="confidence_score_range",
        ),
        CheckConstraint(
            "priority_score IS NULL OR (priority_score >= 0 AND priority_score <= 100)", name="priority_score_range"
        ),
    )
