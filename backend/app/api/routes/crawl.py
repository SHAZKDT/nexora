import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_actor
from app.db.session import get_db
from app.models.enums import CrawlJobStatus
from app.schemas.crawl import (
    CrawlJobDetail,
    CrawlJobPage,
    CrawlJobRead,
    SourceDocumentPage,
    SourceDocumentRead,
    SourceDocumentSummary,
)
from app.services.crawl_service import CrawlService
from app.services.errors import ServiceError
from app.workers.tasks.crawl import run_crawl

logger = logging.getLogger(__name__)
router = APIRouter(tags=["crawling"])

DbSession = Annotated[Session, Depends(get_db)]
Actor = Annotated[str, Depends(get_actor)]

_ERRORS = {
    404: {"description": "Company, crawl job or source not found"},
    409: {"description": "No website (discovery required), a crawl is already running, or the job has finished"},
    503: {"description": "The background queue is unavailable"},
}


class QueueUnavailable(ServiceError):
    status_code = 503


def _summary(document) -> SourceDocumentSummary:  # noqa: ANN001
    text = " ".join((document.extracted_text or "").split())
    return SourceDocumentSummary.model_validate(document).model_copy(update={"excerpt": text[:300]})


@router.post(
    "/companies/{company_id}/crawl",
    response_model=CrawlJobRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses=_ERRORS,
)
def start_crawl(company_id: uuid.UUID, db: DbSession, actor: Actor) -> CrawlJobRead:
    """Start crawling the company's website in the background. Only the company's own domains are
    visited, robots.txt is respected, and logins, CAPTCHAs and paywalls are never bypassed."""
    service = CrawlService(db)
    job = service.start(company_id, actor=actor)
    try:
        job.celery_task_id = run_crawl.delay(str(job.id)).id
    except Exception as exc:  # noqa: BLE001
        logger.exception("could not queue crawl", extra={"crawl_job_id": str(job.id)})
        job.status = CrawlJobStatus.FAILED
        job.error_message = "The background worker queue is unavailable."
        db.commit()
        raise QueueUnavailable(job.error_message) from exc
    db.commit()
    return CrawlJobRead.model_validate(service.get(job.id))


@router.get("/crawl-jobs", response_model=CrawlJobPage)
def list_crawl_jobs(
    db: DbSession,
    status_filter: Annotated[CrawlJobStatus | None, Query(alias="status")] = None,
    company_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CrawlJobPage:
    """Crawl jobs, newest first."""
    items, total = CrawlService(db).search(status=status_filter, company_id=company_id, limit=limit, offset=offset)
    return CrawlJobPage(items=[CrawlJobRead.model_validate(j) for j in items], total=total, limit=limit, offset=offset)


@router.get("/crawl-jobs/{job_id}", response_model=CrawlJobDetail, responses=_ERRORS)
def get_crawl_job(job_id: uuid.UUID, db: DbSession) -> CrawlJobDetail:
    """Progress, counts and every selected page with its outcome."""
    return CrawlJobDetail.model_validate(CrawlService(db).get(job_id))


@router.post("/crawl-jobs/{job_id}/cancel", response_model=CrawlJobRead, responses=_ERRORS)
def cancel_crawl_job(job_id: uuid.UUID, db: DbSession, actor: Actor) -> CrawlJobRead:
    """Cancel a pending crawl immediately, or stop a running one before its next page."""
    return CrawlJobRead.model_validate(CrawlService(db).cancel(job_id, actor=actor))


@router.get("/companies/{company_id}/sources", response_model=SourceDocumentPage, responses=_ERRORS)
def list_company_sources(
    company_id: uuid.UUID,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SourceDocumentPage:
    """Source documents (fetched pages) for the company, newest first, with a short excerpt."""
    items, total = CrawlService(db).sources(company_id, limit=limit, offset=offset)
    return SourceDocumentPage(
        company_id=company_id, items=[_summary(d) for d in items], total=total, limit=limit, offset=offset
    )


@router.get("/companies/{company_id}/sources/{source_id}", response_model=SourceDocumentRead, responses=_ERRORS)
def get_company_source(company_id: uuid.UUID, source_id: uuid.UUID, db: DbSession) -> SourceDocumentRead:
    """One source document with its full extracted text (untrusted website content)."""
    document = CrawlService(db).source(company_id, source_id)
    return SourceDocumentRead.model_validate(document).model_copy(update={"excerpt": _summary(document).excerpt})
