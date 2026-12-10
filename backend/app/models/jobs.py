import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import JSONType, str_enum
from app.models.enums import CrawlJobStatus, CrawlPageStatus, JobStatus, PageCategory

if TYPE_CHECKING:
    from app.models.company import Company


class ResearchJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One end-to-end research run for a company (crawl, extract, analyse, qualify)."""

    __tablename__ = "research_jobs"

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[JobStatus] = mapped_column(
        str_enum(JobStatus, "job_status"), default=JobStatus.PENDING, nullable=False, index=True
    )
    requested_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    celery_task_id: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    crawl_jobs: Mapped[list["CrawlJob"]] = relationship(back_populates="research_job")


class CrawlJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Crawling the website of one company. Produces SourceDocuments; one CrawlPage per selected URL.

    Counters: pages_discovered = relevant in-scope pages considered for crawling; pages_fetched =
    pages processed successfully (stored or duplicate); pages_failed = errors; pages_blocked =
    robots.txt, login/CAPTCHA/paywall or policy blocks.
    """

    __tablename__ = "crawl_jobs"

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    research_job_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("research_jobs.id", ondelete="SET NULL"), index=True
    )
    company_website_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("company_websites.id", ondelete="SET NULL"), index=True
    )
    start_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    # Domains this crawl may visit (the company's approved website domains and their subdomains).
    scope_domains: Mapped[list | None] = mapped_column(JSONType)
    status: Mapped[CrawlJobStatus] = mapped_column(
        str_enum(CrawlJobStatus, "crawl_job_status"), default=CrawlJobStatus.PENDING, nullable=False, index=True
    )
    # None until robots.txt has been checked.
    robots_allowed: Mapped[bool | None] = mapped_column()
    pages_discovered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pages_fetched: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pages_failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pages_blocked: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    celery_task_id: Mapped[str | None] = mapped_column(String(64))
    requested_by: Mapped[str | None] = mapped_column(String(255))
    error_message: Mapped[str | None] = mapped_column(Text)
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    company: Mapped["Company"] = relationship()
    research_job: Mapped[ResearchJob | None] = relationship(back_populates="crawl_jobs")
    pages: Mapped[list["CrawlPage"]] = relationship(
        back_populates="crawl_job",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CrawlPage.priority, CrawlPage.created_at",
    )

    __table_args__ = (
        CheckConstraint(
            "pages_discovered >= 0 AND pages_fetched >= 0 AND pages_failed >= 0", name="page_counts_non_negative"
        ),
        CheckConstraint("pages_blocked >= 0", name="pages_blocked_non_negative"),
        Index("ix_crawl_jobs_created_at", "created_at"),
    )


class CrawlPage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One URL selected during a crawl, with what happened to it."""

    __tablename__ = "crawl_pages"

    crawl_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("crawl_jobs.id", ondelete="CASCADE"), nullable=False
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    category: Mapped[PageCategory] = mapped_column(str_enum(PageCategory, "page_category"), nullable=False)
    depth: Mapped[int] = mapped_column(Integer, nullable=False)
    # Lower is crawled first.
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[CrawlPageStatus] = mapped_column(
        str_enum(CrawlPageStatus, "crawl_page_status"), default=CrawlPageStatus.QUEUED, nullable=False
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    http_status: Mapped[int | None] = mapped_column(Integer)
    final_url: Mapped[str | None] = mapped_column(String(2048))
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("source_documents.id", ondelete="SET NULL"), index=True
    )

    crawl_job: Mapped[CrawlJob] = relationship(back_populates="pages")

    __table_args__ = (
        Index("ix_crawl_pages_job_url", "crawl_job_id", "url", unique=True),
        Index("ix_crawl_pages_job_status", "crawl_job_id", "status"),
    )
