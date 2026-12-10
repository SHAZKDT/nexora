"""Starting, tracking and cancelling website crawls; reading the stored source documents."""

import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.base import utcnow
from app.models.company import Company
from app.models.enums import CrawlJobStatus, VerificationStatus, WebsiteDiscoveryStatus
from app.models.jobs import CrawlJob
from app.models.research import SourceDocument
from app.repositories.audit_repository import AuditRepository
from app.services.company_service import CompanyService
from app.services.errors import ConflictError, NotFoundError

logger = logging.getLogger(__name__)

ACTIVE = (CrawlJobStatus.PENDING, CrawlJobStatus.RUNNING)


class CrawlService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.audit = AuditRepository(session)

    # ---- jobs --------------------------------------------------------------------------------

    def start(self, company_id: uuid.UUID, *, actor: str) -> CrawlJob:
        company: Company = CompanyService(self.session).get(company_id)
        if company.website_discovery_status == WebsiteDiscoveryStatus.REQUIRED or not company.website:
            raise ConflictError(
                "This company has no website yet. Add its website (automatic discovery needs a search provider, "
                "which is not configured).",
                reason="website_discovery_required",
            )
        active = self.session.scalars(
            select(CrawlJob).where(CrawlJob.company_id == company.id, CrawlJob.status.in_(ACTIVE))
        ).first()
        if active:
            raise ConflictError(
                "A crawl is already running for this company.", reason="crawl_active", crawl_job_id=active.id
            )

        domains = sorted(
            {w.domain for w in company.websites if w.verification_status != VerificationStatus.REJECTED}
            | ({company.primary_domain} if company.primary_domain else set())
        )
        primary = next((w for w in company.websites if w.domain == company.primary_domain), None)
        job = CrawlJob(
            company_id=company.id,
            company_website_id=primary.id if primary else None,
            start_url=company.website,
            scope_domains=domains,
            requested_by=actor,
        )
        self.session.add(job)
        self.session.flush()
        self.audit.record(
            actor=actor,
            action="crawl.requested",
            entity_type="company",
            entity_id=str(company.id),
            details={"crawl_job_id": str(job.id), "start_url": job.start_url, "scope": domains},
        )
        self.session.commit()
        return job

    def cancel(self, job_id: uuid.UUID, *, actor: str) -> CrawlJob:
        job = self.get(job_id)
        if job.status not in ACTIVE:
            raise ConflictError(f"This crawl has already {job.status.value}.", status=job.status.value)
        if job.status == CrawlJobStatus.PENDING:
            job.status = CrawlJobStatus.CANCELLED  # the worker skips jobs that are no longer pending
            job.finished_at = utcnow()
        job.cancel_requested_at = utcnow()  # a running crawl stops before its next page
        self.audit.record(
            actor=actor, action="crawl.cancel_requested", entity_type="crawl_job", entity_id=str(job.id), details=None
        )
        self.session.commit()
        return job

    def get(self, job_id: uuid.UUID) -> CrawlJob:
        job = self.session.scalars(
            select(CrawlJob)
            .options(selectinload(CrawlJob.pages), selectinload(CrawlJob.company))
            .where(CrawlJob.id == job_id)
        ).first()
        if job is None:
            raise NotFoundError("Crawl job not found", crawl_job_id=job_id)
        return job

    def search(
        self,
        *,
        status: CrawlJobStatus | None,
        company_id: uuid.UUID | None,
        limit: int,
        offset: int,
    ) -> tuple[list[CrawlJob], int]:
        stmt = select(CrawlJob)
        if status:
            stmt = stmt.where(CrawlJob.status == status)
        if company_id:
            stmt = stmt.where(CrawlJob.company_id == company_id)
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = self.session.scalars(
            stmt.options(selectinload(CrawlJob.company))
            .order_by(CrawlJob.created_at.desc(), CrawlJob.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return list(items), total

    # ---- sources -----------------------------------------------------------------------------

    def sources(self, company_id: uuid.UUID, *, limit: int, offset: int) -> tuple[list[SourceDocument], int]:
        CompanyService(self.session).get(company_id)
        stmt = select(SourceDocument).where(SourceDocument.company_id == company_id)
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = self.session.scalars(
            stmt.order_by(SourceDocument.fetched_at.desc().nulls_last(), SourceDocument.id).limit(limit).offset(offset)
        ).all()
        return list(items), total

    def source(self, company_id: uuid.UUID, source_id: uuid.UUID) -> SourceDocument:
        CompanyService(self.session).get(company_id)
        document = self.session.get(SourceDocument, source_id)
        if document is None or document.company_id != company_id:
            raise NotFoundError("Source document not found", source_id=source_id)
        return document
