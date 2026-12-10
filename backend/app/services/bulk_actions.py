"""Bulk actions from the company list: each company is started or skipped with a reason.

Uses the same services and rules as the single-company actions (e.g. crawl needs a website, AI
research needs stored pages, discovery needs research and products)."""

import logging
import uuid
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.company import Company
from app.models.enums import JobStatus
from app.services.errors import ServiceError

logger = logging.getLogger(__name__)


def _queue(session: Session, job: object, send: Callable[[], str], failed_status: object) -> None:
    """Send the job to the worker queue; if the queue is down, the job is marked failed (not left pending)."""
    try:
        job.celery_task_id = send()  # type: ignore[attr-defined]
    except Exception:
        job.status = failed_status  # type: ignore[attr-defined]
        job.error_message = "The background worker queue is unavailable."  # type: ignore[attr-defined]
        session.commit()
        raise
    session.commit()


def _crawl(session: Session, company_id: uuid.UUID, actor: str) -> str:
    from app.models.enums import CrawlJobStatus
    from app.services.crawl_service import CrawlService
    from app.workers.tasks.crawl import run_crawl

    job = CrawlService(session).start(company_id, actor=actor)
    _queue(session, job, lambda: run_crawl.delay(str(job.id)).id, CrawlJobStatus.FAILED)
    return "Website research started"


def _research(session: Session, company_id: uuid.UUID, actor: str) -> str:
    from app.services.research_jobs import ResearchJobService
    from app.workers.tasks.research import queue_research

    job = ResearchJobService(session).start(company_id, actor=actor)
    _queue(session, job, lambda: queue_research(job.id), JobStatus.FAILED)
    return "AI research queued"


def _discover(session: Session, company_id: uuid.UUID, actor: str) -> str:
    from app.services.opportunity_service import OpportunityDiscoveryService
    from app.workers.tasks.research import queue_discovery

    job = OpportunityDiscoveryService(session).start(company_id, actor=actor)
    _queue(session, job, lambda: queue_discovery(job.id), JobStatus.FAILED)
    return "Opportunity discovery queued"


def _qualify(session: Session, company_id: uuid.UUID, actor: str) -> str:
    from app.services.qualification_service import QualificationService

    QualificationService(session).qualify_one(company_id)
    return "Scored against the active ICP"


def _delete(session: Session, company_id: uuid.UUID, actor: str) -> str:
    from app.services.company_service import CompanyService

    CompanyService(session).delete(company_id, actor=actor)
    return "Deleted"


ACTIONS: dict[str, Callable[[Session, uuid.UUID, str], str]] = {
    "crawl": _crawl,
    "research": _research,
    "discover": _discover,
    "qualify": _qualify,
    "delete": _delete,
}


def run(session: Session, action: str, company_ids: list[uuid.UUID], *, actor: str) -> list[dict]:
    names = dict(session.execute(select(Company.id, Company.company_name).where(Company.id.in_(company_ids))).all())
    results = []
    for company_id in dict.fromkeys(company_ids):
        name = names.get(company_id)
        try:
            message = ACTIONS[action](session, company_id, actor)
            results.append({"company_id": company_id, "company_name": name, "outcome": "started", "message": message})
        except ServiceError as exc:
            session.rollback()
            results.append(
                {"company_id": company_id, "company_name": name, "outcome": "skipped", "message": exc.message}
            )
        except Exception:  # noqa: BLE001 - e.g. the queue is down; report and continue
            session.rollback()
            logger.exception("bulk action failed", extra={"action": action, "company_id": str(company_id)})
            results.append(
                {"company_id": company_id, "company_name": name, "outcome": "failed", "message": "Could not be started"}
            )
    return results
