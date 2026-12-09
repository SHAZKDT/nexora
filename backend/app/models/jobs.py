import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import str_enum
from app.models.enums import JobStatus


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
    """Crawling one website of a company. Produces SourceDocuments."""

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
    status: Mapped[JobStatus] = mapped_column(
        str_enum(JobStatus, "job_status"), default=JobStatus.PENDING, nullable=False, index=True
    )
    # None until robots.txt has been checked.
    robots_allowed: Mapped[bool | None] = mapped_column(Boolean)
    pages_discovered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pages_fetched: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pages_failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    celery_task_id: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    research_job: Mapped[ResearchJob | None] = relationship(back_populates="crawl_jobs")

    __table_args__ = (
        CheckConstraint(
            "pages_discovered >= 0 AND pages_fetched >= 0 AND pages_failed >= 0", name="page_counts_non_negative"
        ),
    )
