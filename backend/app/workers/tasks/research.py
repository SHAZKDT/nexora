"""Celery task: AI research for one company. Runs on the "research" queue, whose worker runs one
model call at a time so a local model is never asked to do several inferences at once."""

import logging
import uuid

from celery.exceptions import SoftTimeLimitExceeded

from app.ai.provider_factory import get_ai_provider
from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.services.job_recovery import fail_stale_jobs, research_time_limit
from app.services.research_jobs import ResearchJobService
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)
_settings = get_settings()
_LIMIT = research_time_limit(_settings) - 60


@celery_app.task(name="research.run", soft_time_limit=_LIMIT, time_limit=_LIMIT + 60)
def run_research(job_id: str) -> None:
    with get_sessionmaker()() as session:
        fail_stale_jobs(session, get_settings())
        service = ResearchJobService(session)
        try:
            job = service.run(uuid.UUID(job_id), get_ai_provider())
            if job.status == "completed":
                _requalify(session, job.company_id)
                _discover(session, job.company_id)
        except SoftTimeLimitExceeded:
            service.fail(uuid.UUID(job_id), "The AI research took too long and was stopped")
        except Exception:  # noqa: BLE001 - must end in a final state; crawled data is untouched
            logger.exception("research job failed", extra={"research_job_id": job_id})
            service.fail(uuid.UUID(job_id), "The AI research stopped unexpectedly")


def _requalify(session, company_id: uuid.UUID) -> None:  # noqa: ANN001
    """New research changes the evidence: re-score the company against the active ICP (if any)."""
    from app.services.qualification_service import QualificationService

    try:
        service = QualificationService(session)
        if service.active_icp() is not None:
            service.qualify_one(company_id)
    except Exception:  # noqa: BLE001 - research stays completed even if scoring fails
        session.rollback()
        logger.exception("qualification after research failed", extra={"company_id": str(company_id)})


def _discover(session, company_id: uuid.UUID) -> None:  # noqa: ANN001
    """New research: look for sales opportunities (queued behind any other model work)."""
    from app.services.opportunity_service import OpportunityDiscoveryService

    try:
        job = OpportunityDiscoveryService(session).start_after_research(company_id)
        if job is not None:
            job.celery_task_id = queue_discovery(job.id)
            session.commit()
    except Exception:  # noqa: BLE001 - research stays completed
        session.rollback()
        logger.exception("could not start opportunity discovery", extra={"company_id": str(company_id)})


@celery_app.task(name="research.discover_opportunities", soft_time_limit=_LIMIT, time_limit=_LIMIT + 60)
def run_discovery(job_id: str) -> None:
    from app.services.opportunity_service import OpportunityDiscoveryService

    with get_sessionmaker()() as session:
        fail_stale_jobs(session, get_settings())
        service = OpportunityDiscoveryService(session)
        try:
            service.run(uuid.UUID(job_id), get_ai_provider())
        except SoftTimeLimitExceeded:
            service.fail(uuid.UUID(job_id), "Opportunity discovery took too long and was stopped")
        except Exception:  # noqa: BLE001 - must end in a final state
            logger.exception("opportunity discovery failed", extra={"job_id": job_id})
            service.fail(uuid.UUID(job_id), "Opportunity discovery stopped unexpectedly")


def queue_research(job_id: uuid.UUID) -> str:
    return run_research.delay(str(job_id)).id


def queue_discovery(job_id: uuid.UUID) -> str:
    return run_discovery.delay(str(job_id)).id
