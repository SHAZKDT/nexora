"""Celery task: crawl one company. Runs on the "crawl" queue (the crawl worker has Chromium).

Each job is isolated: any error ends that job as failed and never affects other jobs.
"""

import asyncio
import logging
import uuid

from celery.exceptions import SoftTimeLimitExceeded

from app.core.config import get_settings
from app.db.base import utcnow
from app.db.session import get_sessionmaker
from app.models.enums import CrawlJobStatus
from app.models.jobs import CrawlJob
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)
_settings = get_settings()


@celery_app.task(
    name="crawl.run",
    soft_time_limit=_settings.crawl_job_timeout_seconds + 120,
    time_limit=_settings.crawl_job_timeout_seconds + 180,
)
def run_crawl(job_id: str) -> None:
    with get_sessionmaker()() as session:
        from app.services.job_recovery import fail_stale_jobs

        fail_stale_jobs(session, get_settings())
        job = session.get(CrawlJob, uuid.UUID(job_id))
        if job is None or job.status != CrawlJobStatus.PENDING:
            logger.info("crawl job not pending; skipping", extra={"crawl_job_id": job_id})
            return
        job.status = CrawlJobStatus.RUNNING
        job.started_at = utcnow()
        session.commit()
        try:
            asyncio.run(_crawl(session, job))
        except SoftTimeLimitExceeded:
            _fail(session, job_id, "The crawl took too long and was stopped")
        except Exception:  # noqa: BLE001 - one job's failure must not affect others
            logger.exception("crawl job failed", extra={"crawl_job_id": job_id})
            _fail(session, job_id, "The crawl stopped unexpectedly")
        logger.info("crawl job finished", extra={"crawl_job_id": job_id})
        _start_research(session, job_id)


def _start_research(session, job_id: str) -> None:  # noqa: ANN001
    """After a crawl that stored pages, queue AI research for the company (if enabled)."""
    from app.services.research_jobs import ResearchJobService

    try:
        session.rollback()
        job = session.get(CrawlJob, uuid.UUID(job_id))
        if job is None or job.status not in (CrawlJobStatus.COMPLETED, CrawlJobStatus.PARTIAL):
            return
        research = ResearchJobService(session).start_after_crawl(job)
        if research is not None:
            research.celery_task_id = celery_app.send_task("research.run", args=[str(research.id)]).id
            session.commit()
    except Exception:  # noqa: BLE001 - the crawl result stands even if research cannot be queued
        logger.exception("could not queue research after crawl", extra={"crawl_job_id": job_id})


async def _crawl(session, job: CrawlJob) -> None:  # noqa: ANN001
    # Imported here so the API process never loads the browser stack.
    from app.core.redis import get_redis
    from app.crawler.engine import CrawlEngine
    from app.crawler.fetcher import Crawl4AIFetcher
    from app.crawler.netguard import GuardProxy
    from app.crawler.ratelimit import RedisDomainRateLimiter
    from app.crawler.robots import RobotsCache

    settings = get_settings()
    with GuardProxy(settings) as guard:
        robots = RobotsCache(guard.url, settings.crawl_user_agent, settings.crawl_page_timeout_seconds)

        def blocked_reason(host: str) -> str | None:
            return next((reason for h, reason in reversed(guard.stats.blocked) if h == host), None)

        try:
            async with Crawl4AIFetcher(settings, guard.url) as fetcher:
                engine = CrawlEngine(
                    session, settings, fetcher, robots, RedisDomainRateLimiter(get_redis()), blocked_reason
                )
                await engine.run(job)
        finally:
            robots.close()


def _fail(session, job_id: str, message: str) -> None:  # noqa: ANN001
    session.rollback()
    job = session.get(CrawlJob, uuid.UUID(job_id))
    if job is None:
        return
    job.status = CrawlJobStatus.PARTIAL if job.pages_fetched else CrawlJobStatus.FAILED
    job.error_message = message
    job.finished_at = utcnow()
    session.commit()
