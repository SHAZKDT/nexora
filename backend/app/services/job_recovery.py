"""Recovering jobs interrupted by a worker restart or crash.

A job whose worker died stays "running" forever otherwise. A job still running after its task's
hard time limit cannot really be running any more (Celery would have killed it), so it is marked
failed and can be started again. This runs when a worker starts and before each job starts.
"""

import logging
from datetime import timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import utcnow
from app.models.enums import CrawlJobStatus, JobStatus
from app.models.jobs import CrawlJob, ResearchJob

logger = logging.getLogger(__name__)

INTERRUPTED = "Interrupted: the worker stopped before this job finished. Start it again."


def research_time_limit(settings: Settings) -> int:
    """Hard limit of a research task in seconds (all attempts plus margin)."""
    return int(settings.ai_timeout * (settings.ai_max_retries + 1)) + 180


def crawl_time_limit(settings: Settings) -> int:
    return settings.crawl_job_timeout_seconds + 180


def fail_stale_jobs(session: Session, settings: Settings) -> dict[str, int]:
    now = utcnow()
    research = session.execute(
        update(ResearchJob)
        .where(
            ResearchJob.status == JobStatus.RUNNING,
            ResearchJob.started_at < now - timedelta(seconds=research_time_limit(settings)),
        )
        .values(status=JobStatus.FAILED, error_message=INTERRUPTED, finished_at=now)
    ).rowcount
    crawls = 0
    for status, has_pages in ((CrawlJobStatus.PARTIAL, True), (CrawlJobStatus.FAILED, False)):
        crawls += session.execute(
            update(CrawlJob)
            .where(
                CrawlJob.status == CrawlJobStatus.RUNNING,
                CrawlJob.started_at < now - timedelta(seconds=crawl_time_limit(settings)),
                (CrawlJob.pages_fetched > 0) if has_pages else (CrawlJob.pages_fetched == 0),
            )
            .values(status=status, error_message=INTERRUPTED, finished_at=now)
        ).rowcount
    session.commit()
    if research or crawls:
        logger.warning("marked interrupted jobs as failed", extra={"research": research, "crawls": crawls})
    return {"research": research, "crawls": crawls}
