import logging
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_actor
from app.db.session import get_db
from app.models.enums import JobStatus
from app.schemas.research import ResearchJobPage, ResearchJobRead
from app.services.errors import ServiceError
from app.services.research_jobs import ResearchJobService
from app.workers.tasks.research import queue_research

logger = logging.getLogger(__name__)
router = APIRouter(tags=["ai research"])

DbSession = Annotated[Session, Depends(get_db)]
Actor = Annotated[str, Depends(get_actor)]

_ERRORS = {
    404: {"description": "Company or research job not found"},
    409: {"description": "No stored website pages, or AI research already running"},
    503: {"description": "The background queue is unavailable"},
}


class QueueUnavailable(ServiceError):
    status_code = 503


@router.post(
    "/companies/{company_id}/research",
    response_model=ResearchJobRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_ERRORS,
)
def start_research(company_id: uuid.UUID, db: DbSession, actor: Actor) -> ResearchJobRead:
    """Analyse the company's stored website pages with the local AI model, in the background.
    Results appear at GET /api/companies/{company_id}/research. Runs automatically after a crawl."""
    service = ResearchJobService(db)
    job = service.start(company_id, actor=actor)
    try:
        job.celery_task_id = queue_research(job.id)
    except Exception as exc:  # noqa: BLE001
        logger.exception("could not queue research", extra={"research_job_id": str(job.id)})
        job.status = JobStatus.FAILED
        job.error_message = "The background worker queue is unavailable."
        db.commit()
        raise QueueUnavailable(job.error_message) from exc
    db.commit()
    return ResearchJobRead.model_validate(service.get(job.id))


@router.get("/research-jobs", response_model=ResearchJobPage)
def list_research_jobs(
    db: DbSession,
    company_id: uuid.UUID | None = None,
    status_filter: Annotated[JobStatus | None, Query(alias="status")] = None,
    kind: Annotated[Literal["company_research", "opportunity_discovery"] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ResearchJobPage:
    """AI runs (company research and opportunity discovery), newest first, with model, duration,
    token usage and status."""
    items, total = ResearchJobService(db).search(
        company_id=company_id, status=status_filter, limit=limit, offset=offset, kind=kind
    )
    return ResearchJobPage(
        items=[ResearchJobRead.model_validate(j) for j in items], total=total, limit=limit, offset=offset
    )


@router.get("/research-jobs/{job_id}", response_model=ResearchJobRead, responses=_ERRORS)
def get_research_job(job_id: uuid.UUID, db: DbSession) -> ResearchJobRead:
    return ResearchJobRead.model_validate(ResearchJobService(db).get(job_id))
