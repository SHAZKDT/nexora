import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.company import CompanyStatus, WebsiteSource


class CompanyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    website: str | None = Field(None, max_length=2048)
    country: str | None = Field(None, max_length=100)
    city: str | None = Field(None, max_length=100)
    industry: str | None = Field(None, max_length=255)
    notes: str | None = Field(None, max_length=10_000)

    @field_validator("name", "website", "country", "city", "industry", "notes", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value


class CompanyWebsiteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    url: str
    domain: str
    is_primary: bool
    source: WebsiteSource
    verified: bool
    created_at: datetime


class CompanyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    primary_domain: str | None
    country: str | None
    city: str | None
    industry_input: str | None
    notes: str | None
    status: CompanyStatus
    created_at: datetime
    updated_at: datetime
    websites: list[CompanyWebsiteRead] = []


class CompanyPage(BaseModel):
    items: list[CompanyRead]
    total: int
    limit: int
    offset: int
