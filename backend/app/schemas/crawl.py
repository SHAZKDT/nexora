import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, computed_field

from app.core.config import get_settings
from app.models.enums import CrawlJobStatus, CrawlPageStatus, CrawlStatus, PageCategory, SourceType


class CrawlCompanyRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_name: str
    website: str | None


class CrawlPageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    url: str
    final_url: str | None
    category: PageCategory
    depth: int
    status: CrawlPageStatus
    attempts: int
    http_status: int | None
    error: str | None
    duration_ms: int | None
    fetched_at: datetime | None
    source_document_id: uuid.UUID | None


class CrawlJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company: CrawlCompanyRef
    status: CrawlJobStatus
    start_url: str
    scope_domains: list[str] | None
    robots_allowed: bool | None
    pages_discovered: int
    pages_fetched: int
    pages_failed: int
    pages_blocked: int
    error_message: str | None
    requested_by: str | None
    cancel_requested_at: datetime | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def pages_processed(self) -> int:
        return self.pages_fetched + self.pages_failed + self.pages_blocked

    @computed_field  # type: ignore[prop-decorator]
    @property
    def progress_percent(self) -> int:
        if self.status not in (CrawlJobStatus.PENDING, CrawlJobStatus.RUNNING):
            return 100
        planned = min(self.pages_discovered, get_settings().crawl_max_pages)
        return int(self.pages_processed * 100 / planned) if planned else 0


class CrawlJobDetail(CrawlJobRead):
    pages: list[CrawlPageRead] = []


class CrawlJobPage(BaseModel):
    items: list[CrawlJobRead]
    total: int
    limit: int
    offset: int


class SourceDocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    crawl_job_id: uuid.UUID | None
    source_url: str | None
    source_type: SourceType
    page_title: str | None
    content_hash: str | None
    http_status: int | None
    fetched_at: datetime | None
    crawl_status: CrawlStatus
    evidence_metadata: dict | None
    excerpt: str = ""


class SourceDocumentRead(SourceDocumentSummary):
    # Untrusted text from the website: display as plain text only.
    extracted_text: str | None


class SourceDocumentPage(BaseModel):
    company_id: uuid.UUID
    items: list[SourceDocumentSummary]
    total: int
    limit: int
    offset: int
