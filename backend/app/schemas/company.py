import uuid
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import (
    CompanyStatus,
    DuplicateStatus,
    VerificationStatus,
    WebsiteDiscoveryStatus,
    WebsiteSource,
    WebsiteType,
)


def _strip(value: object) -> object:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


class _CompanyFields(BaseModel):
    """Fields a salesperson can supply. Never filled in by AI."""

    website: str | None = Field(None, max_length=2048)
    industry: str | None = Field(None, max_length=255)
    country: str | None = Field(None, max_length=100)
    city: str | None = Field(None, max_length=100)
    company_description: str | None = Field(None, max_length=20_000)
    employee_range: str | None = Field(None, max_length=50, examples=["51-200"])
    revenue_range: str | None = Field(None, max_length=50, examples=["$10M-$50M"])
    linkedin_url: str | None = Field(None, max_length=2048)
    notes: str | None = Field(None, max_length=10_000)

    @field_validator("*", mode="before")
    @classmethod
    def _strip_strings(cls, value: object) -> object:
        return _strip(value)


class CompanyCreate(_CompanyFields):
    company_name: str = Field(..., min_length=1, max_length=255)


class CompanyUpdate(_CompanyFields):
    """PATCH body: only the fields sent are changed. Send null to clear an optional field."""

    company_name: str | None = Field(None, min_length=1, max_length=255)
    company_status: CompanyStatus | None = None
    # The only manual duplicate decision: "this is not a duplicate". Merging is never automatic.
    duplicate_status: Literal[DuplicateStatus.REVIEWED_DISTINCT] | None = None

    @field_validator("company_name", "company_status", "duplicate_status")
    @classmethod
    def _not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("cannot be null")
        return value


class CompanyWebsiteCreate(BaseModel):
    website_url: str = Field(..., min_length=1, max_length=2048)
    website_type: WebsiteType = WebsiteType.SECONDARY


class CompanyWebsiteUpdate(BaseModel):
    website_type: WebsiteType | None = None
    verification_status: VerificationStatus | None = None


class CompanyWebsiteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    website_url: str
    domain: str
    website_type: WebsiteType
    verification_status: VerificationStatus
    source: WebsiteSource
    created_at: datetime


class CompanyRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_name: str
    website: str | None
    country: str | None


class CompanyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_name: str
    normalized_name: str
    website: str | None
    primary_domain: str | None
    website_discovery_status: WebsiteDiscoveryStatus
    industry: str | None
    country: str | None
    city: str | None
    company_description: str | None
    employee_range: str | None
    revenue_range: str | None
    linkedin_url: str | None
    company_status: CompanyStatus
    duplicate_status: DuplicateStatus
    possible_duplicate_of: CompanyRef | None
    notes: str | None
    created_at: datetime
    updated_at: datetime
    websites: list[CompanyWebsiteRead] = []


class CompanySort(StrEnum):
    CREATED_DESC = "-created_at"
    CREATED_ASC = "created_at"
    UPDATED_DESC = "-updated_at"
    NAME_ASC = "company_name"
    NAME_DESC = "-company_name"
    ICP_DESC = "-icp_score"
    ICP_ASC = "icp_score"


class CompanyFilters(BaseModel):
    search: str | None = None
    country: str | None = None
    city: str | None = None
    industry: str | None = None
    company_status: CompanyStatus | None = None
    duplicate_status: DuplicateStatus | None = None
    has_website: bool | None = None
    research_status: Literal["in_progress", "researched", "failed", "crawled", "not_started"] | None = None
    opportunity_status: Literal["to_review", "accepted", "rejected", "none"] | None = None
    qualification_status: (
        Literal["strong_fit", "potential_fit", "weak_fit", "disqualified", "needs_review", "not_scored"] | None
    ) = None
    min_icp_score: float | None = None
    max_icp_score: float | None = None


class CompanyListItem(CompanyRead):
    """A company with its research, ICP and opportunity status (see app.services.company_overview)."""

    research_status: str = "not_started"
    qualification_status: str | None = None
    icp_score: float | None = None
    opportunity_status: str = "none"
    opportunities_to_review: int = 0
    opportunities_total: int = 0


class CompanyPage(BaseModel):
    items: list[CompanyListItem]
    total: int
    limit: int
    offset: int


class CompanyFacets(BaseModel):
    industries: list[str]
    countries: list[str]
    cities: list[str]
    research_status_counts: dict[str, int]


class BulkRequest(BaseModel):
    action: Literal["crawl", "research", "discover", "qualify", "delete"]
    company_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class BulkOutcome(BaseModel):
    company_id: uuid.UUID
    company_name: str | None
    outcome: Literal["started", "skipped", "failed"]
    message: str


class BulkResult(BaseModel):
    results: list[BulkOutcome]
