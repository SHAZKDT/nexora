import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import QualificationStatus
from app.qualification.criteria import ICPCriteria


class ICPCreate(BaseModel):
    """Saving always creates a new version (earlier versions stay unchanged for reproducibility)."""

    name: Annotated[str, Field(min_length=1, max_length=255)] = "Default"
    description: Annotated[str | None, Field(max_length=5000)] = None
    change_note: Annotated[str | None, Field(max_length=2000)] = None
    criteria: ICPCriteria
    activate: bool = True


class ICPRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    version: int
    description: str | None
    change_note: str | None
    is_active: bool
    criteria: ICPCriteria
    created_by: str | None
    created_at: datetime


class ProductBase(BaseModel):
    description: Annotated[str | None, Field(max_length=5000)] = None
    category: Annotated[str | None, Field(max_length=100)] = None
    keywords: Annotated[list[str], Field(max_length=100)] = []
    problems_solved: Annotated[list[str], Field(max_length=100)] = []
    target_industries: Annotated[list[str], Field(max_length=100)] = []
    target_company_types: Annotated[list[str], Field(max_length=100)] = []
    business_outcomes: Annotated[list[str], Field(max_length=100)] = []
    operational_challenges: Annotated[list[str], Field(max_length=100)] = []
    # When any of these terms is found for a company, the product is not suggested to it.
    disqualifying_conditions: Annotated[list[str], Field(max_length=100)] = []
    is_active: bool = True

    @field_validator(
        "keywords",
        "problems_solved",
        "target_industries",
        "target_company_types",
        "business_outcomes",
        "operational_challenges",
        "disqualifying_conditions",
        mode="before",
    )
    @classmethod
    def _terms(cls, value: object) -> object:
        if value is None:  # products saved before a field existed
            return []
        if isinstance(value, str):
            value = value.split(",")
        if isinstance(value, list):
            out: list[str] = []
            for item in value:
                text = " ".join(str(item).split())
                if text and text.lower() not in {o.lower() for o in out}:
                    out.append(text[:120])
            return out
        return value


class ProductCreate(ProductBase):
    name: Annotated[str, Field(min_length=1, max_length=255)]


class ProductUpdate(ProductBase):
    name: Annotated[str | None, Field(min_length=1, max_length=255)] = None


class ProductRead(ProductCreate):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class CategoryScore(BaseModel):
    category: str
    label: str
    weight: float
    status: Literal["scored", "unknown", "not_configured"]
    score: float | None
    explanation: str
    evidence: list[dict] = []


class QualificationCompany(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_name: str
    primary_domain: str | None
    country: str | None
    industry: str | None


class QualificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    icp_configuration_id: uuid.UUID | None
    icp_version: int | None
    company_research_id: uuid.UUID | None
    qualification_status: QualificationStatus
    icp_score: float | None
    coverage: float | None
    score_breakdown: list[CategoryScore] | None
    disqualification_reasons: list[dict] | None
    signal_adjustments: list[dict] | None
    positive_signals: list[str] | None
    negative_signals: list[str] | None
    missing_information: list[str] | None
    explanation: str | None
    input_hash: str | None
    engine_version: str | None
    is_current: bool
    created_at: datetime


class QualificationRow(QualificationRead):
    company: QualificationCompany


class QualificationTable(BaseModel):
    icp: ICPRead | None
    items: list[QualificationRow]
    total: int
    limit: int
    offset: int
    status_counts: dict[str, int]


class CompanyQualification(BaseModel):
    company_id: uuid.UUID
    current: QualificationRead | None
    history: list[QualificationRead]
