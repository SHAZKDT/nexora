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
            service.run(uuid.UUID(job_id), get_ai_provider())
        except SoftTimeLimitExceeded:
            service.fail(uuid.UUID(job_id), "The AI research took too long and was stopped")
        except Exception:  # noqa: BLE001 - must end in a final state; crawled data is untouched
            logger.exception("research job failed", extra={"research_job_id": job_id})
            service.fail(uuid.UUID(job_id), "The AI research stopped unexpectedly")


def queue_research(job_id: uuid.UUID) -> str:
    return run_research.delay(str(job_id)).id
