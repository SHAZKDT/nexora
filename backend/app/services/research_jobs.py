"""AI research jobs: start, run (in a Celery worker), track, and read results.

AI failures only mark the research job failed: crawled source documents are never modified.
Identical input (same pages, model, prompt version and budget) reuses the earlier result instead
of calling the model again.
"""

import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.ai.base import AIProvider, AIProviderError
from app.ai.research_service import CompanyResearchAI, ResearchFailed, prepare_sources
from app.core.config import Settings, get_settings
from app.db.base import utcnow
from app.models.company import Company
from app.models.enums import CrawlStatus, JobStatus
from app.models.jobs import CrawlJob, ResearchJob
from app.models.research import CompanyResearch, SourceDocument
from app.repositories.audit_repository import AuditRepository
from app.services.company_service import CompanyService
from app.services.errors import ConflictError, NotFoundError

logger = logging.getLogger(__name__)

ACTIVE = (JobStatus.PENDING, JobStatus.RUNNING)


def _documents(session: Session, company_id: uuid.UUID) -> list[SourceDocument]:
    return list(
        session.scalars(
            select(SourceDocument)
            .where(
                SourceDocument.company_id == company_id,
                SourceDocument.crawl_status == CrawlStatus.FETCHED,
                SourceDocument.extracted_text.is_not(None),
            )
            .order_by(SourceDocument.fetched_at.desc().nulls_last(), SourceDocument.created_at.desc())
        ).all()
    )


def _supplied_facts(company: Company) -> str:
    facts = [
        f"{label}: {value}"
        for label, value in (
            ("industry", company.industry),
            ("country", company.country),
            ("city", company.city),
            ("employees (supplied)", company.employee_range),
        )
        if value
    ]
    return "; ".join(facts)


class ResearchJobService:
    def __init__(self, session: Session, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings or get_settings()

    # ---- queries ---------------------------------------------------------------------------

    def get(self, job_id: uuid.UUID) -> ResearchJob:
        job = self.session.scalars(
            select(ResearchJob).options(selectinload(ResearchJob.company)).where(ResearchJob.id == job_id)
        ).first()
        if job is None:
            raise NotFoundError("Research job not found", research_job_id=job_id)
        return job

    def search(
        self,
        *,
        company_id: uuid.UUID | None,
        status: JobStatus | None,
        limit: int,
        offset: int,
        kind: str | None = None,
    ) -> tuple[list[ResearchJob], int]:
        stmt = select(ResearchJob)
        if kind:
            stmt = stmt.where(ResearchJob.kind == kind)
        if company_id:
            stmt = stmt.where(ResearchJob.company_id == company_id)
        if status:
            stmt = stmt.where(ResearchJob.status == status)
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = self.session.scalars(
            stmt.options(selectinload(ResearchJob.company))
            .order_by(ResearchJob.created_at.desc(), ResearchJob.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return list(items), total

    # ---- starting --------------------------------------------------------------------------

    def start(
        self, company_id: uuid.UUID, *, actor: str, trigger: str = "manual", crawl_job_id: uuid.UUID | None = None
    ) -> ResearchJob:
        company = CompanyService(self.session).get(company_id)
        active = self.session.scalars(
            select(ResearchJob).where(
                ResearchJob.company_id == company.id,
                ResearchJob.kind == "company_research",
                ResearchJob.status.in_(ACTIVE),
            )
        ).first()
        if active:
            raise ConflictError(
                "AI research is already running for this company.", reason="research_active", research_job_id=active.id
            )
        if not _documents(self.session, company.id):
            raise ConflictError(
                "No website pages are stored for this company yet. Start website research first.",
                reason="no_sources",
            )
        job = ResearchJob(company_id=company.id, trigger=trigger, crawl_job_id=crawl_job_id)
        self.session.add(job)
        self.session.flush()
        AuditRepository(self.session).record(
            actor=actor,
            action="research.requested",
            entity_type="company",
            entity_id=str(company.id),
            details={"research_job_id": str(job.id), "trigger": trigger},
        )
        self.session.commit()
        return job

    def start_after_crawl(self, crawl_job: CrawlJob) -> ResearchJob | None:
        """Called when a crawl ends: research the company if the crawl stored any page."""
        if not self.settings.ai_auto_research_after_crawl or crawl_job.pages_fetched == 0:
            return None
        try:
            return self.start(crawl_job.company_id, actor="system", trigger="after_crawl", crawl_job_id=crawl_job.id)
        except ConflictError as exc:
            logger.info("research not started after crawl", extra={"reason": exc.extra.get("reason")})
            return None

    # ---- running (Celery worker) -----------------------------------------------------------

    def run(self, job_id: uuid.UUID, provider: AIProvider) -> ResearchJob:
        job = self.get(job_id)
        if job.status != JobStatus.PENDING:
            logger.info("research job not pending; skipping", extra={"research_job_id": str(job.id)})
            return job
        company = job.company
        job.status = JobStatus.RUNNING
        job.started_at = utcnow()
        self.session.commit()

        ai = CompanyResearchAI(provider, self.settings)
        research_input = prepare_sources(
            _documents(self.session, company.id), self.settings, model=provider.model, prompt_version=ai.prompt_version
        )
        job.ai_provider = provider.name
        job.model_name = provider.model
        job.prompt_version = ai.prompt_version
        job.input_hash = research_input.input_hash
        job.source_count = len(research_input.sources)
        job.input_chars = research_input.chars
        warnings = [{"type": "possible_prompt_injection", **w} for w in research_input.injection_warnings]
        if research_input.truncated:
            warnings.append(
                {
                    "type": "input_truncated",
                    "detail": f"Website text was cut to {self.settings.ai_max_input_chars} characters",
                }
            )
        job.warnings = warnings or None

        if not research_input.sources:
            return self._fail(job, "The stored website pages contain no usable text.")

        previous = self.session.scalars(
            select(CompanyResearch)
            .where(CompanyResearch.company_id == company.id, CompanyResearch.input_hash == research_input.input_hash)
            .order_by(CompanyResearch.created_at.desc())
        ).first()
        if previous is not None:
            job.reused_result = True
            return self._finish(job, JobStatus.COMPLETED)

        self.session.commit()  # input details are visible while the model works
        try:
            result = ai.research(
                company_name=company.company_name,
                website=company.website or "",
                supplied_facts=_supplied_facts(company),
                research_input=research_input,
            )
        except ResearchFailed as exc:
            job.attempts = exc.attempts
            job.duration_ms = exc.duration_ms
            job.prompt_tokens = exc.prompt_tokens
            job.completion_tokens = exc.completion_tokens
            return self._fail(job, str(exc))
        except AIProviderError as exc:
            logger.warning("AI provider error", extra={"research_job_id": str(job.id), "error": str(exc)})
            return self._fail(job, f"The AI model could not complete the request: {str(exc)[:300]}")

        output = result.output
        for field_name, values in result.removed_ungrounded.items():
            job.warnings = [
                *(job.warnings or []),
                {"type": "ungrounded_removed", "field": field_name, "values": values},
            ]
        self.session.add(
            CompanyResearch(
                company_id=company.id,
                research_job_id=job.id,
                research_summary=output.company_summary,
                business_model=output.business_model,
                products_and_services=output.products_and_services,
                industries_served=output.industries_served,
                customer_segments=output.customer_segments,
                locations=output.locations,
                technologies=output.technologies,
                operational_signals=output.operational_signals,
                growth_signals=output.growth_signals,
                expansion_signals=output.expansion_signals,
                hiring_signals=output.hiring_signals,
                digital_transformation_signals=output.digital_transformation_signals,
                potential_challenges=output.potential_challenges,
                unknown_information=output.unknown_information,
                research_confidence=result.confidence_level,
                confidence_score=output.confidence,
                evidence_references=result.evidence,
                source_document_ids=[str(s.document_id) for s in research_input.sources],
                input_hash=research_input.input_hash,
                ai_provider=provider.name,
                model_name=result.model,
                prompt_version=ai.prompt_version,
                duration_ms=result.duration_ms,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
            )
        )
        job.attempts = result.attempts
        job.duration_ms = result.duration_ms
        job.prompt_tokens = result.prompt_tokens
        job.completion_tokens = result.completion_tokens
        return self._finish(job, JobStatus.COMPLETED)

    def fail(self, job_id: uuid.UUID, message: str) -> None:
        """Used by the worker when the task itself breaks (e.g. time limit)."""
        self.session.rollback()
        job = self.session.get(ResearchJob, job_id)
        if job is not None and job.status in ACTIVE:
            self._fail(job, message)

    def _fail(self, job: ResearchJob, message: str) -> ResearchJob:
        job.error_message = message[:2000]
        return self._finish(job, JobStatus.FAILED)

    def _finish(self, job: ResearchJob, status: JobStatus) -> ResearchJob:
        job.status = status
        job.finished_at = utcnow()
        AuditRepository(self.session).record(
            actor="system",
            action=f"research.{status.value}",
            entity_type="company",
            entity_id=str(job.company_id),
            details={"research_job_id": str(job.id), "reused": job.reused_result, "error": job.error_message},
        )
        self.session.commit()
        logger.info(
            "research job finished",
            extra={"research_job_id": str(job.id), "status": status, "duration_ms": job.duration_ms},
        )
        return job

    # ---- results ---------------------------------------------------------------------------

    def latest_result(self, company_id: uuid.UUID) -> CompanyResearch | None:
        return self.session.scalars(
            select(CompanyResearch)
            .where(CompanyResearch.company_id == company_id)
            .order_by(CompanyResearch.created_at.desc())
        ).first()
