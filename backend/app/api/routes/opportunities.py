import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_actor
from app.db.session import get_db
from app.models.enums import JobStatus, Priority, ReviewStatus
from app.schemas.opportunity import (
    CompanyOpportunities,
    OpportunityRead,
    OpportunityReview,
    OpportunityTable,
    OpportunityUpdate,
)
from app.schemas.research import ResearchJobRead
from app.services.errors import ServiceError
from app.services.opportunity_service import SORTS, OpportunityDiscoveryService, OpportunityService
from app.workers.tasks.research import queue_discovery

logger = logging.getLogger(__name__)
router = APIRouter(tags=["opportunities"])

DbSession = Annotated[Session, Depends(get_db)]
Actor = Annotated[str, Depends(get_actor)]


class QueueUnavailable(ServiceError):
    status_code = 503


@router.post(
    "/companies/{company_id}/opportunities/discover",
    response_model=ResearchJobRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses={409: {"description": "No research, no products, disqualified, or already running"}},
)
def discover(company_id: uuid.UUID, db: DbSession, actor: Actor) -> ResearchJobRead:
    """Look for sales opportunities in the company's latest AI research with the local model, in the
    background. Runs automatically after AI research."""
    service = OpportunityDiscoveryService(db)
    job = service.start(company_id, actor=actor)
    try:
        job.celery_task_id = queue_discovery(job.id)
    except Exception as exc:  # noqa: BLE001
        logger.exception("could not queue discovery", extra={"job_id": str(job.id)})
        job.status = JobStatus.FAILED
        job.error_message = "The background worker queue is unavailable."
        db.commit()
        raise QueueUnavailable(job.error_message) from exc
    db.commit()
    return ResearchJobRead.model_validate(service.get_job(job.id))


@router.get("/companies/{company_id}/opportunities", response_model=CompanyOpportunities)
def company_opportunities(company_id: uuid.UUID, db: DbSession) -> CompanyOpportunities:
    items = OpportunityService(db).for_company(company_id)
    discovery = OpportunityDiscoveryService(db)
    latest = discovery.latest_job(company_id)
    reason = None
    if discovery._research(company_id) is None:
        reason = "Run AI research first."
    elif not discovery._products():
        reason = "Add our products and services on the ICP settings page first."
    return CompanyOpportunities(
        items=[OpportunityRead.model_validate(o) for o in items],
        latest_job=ResearchJobRead.model_validate(latest) if latest else None,
        can_discover=reason is None,
        reason=reason,
    )


@router.get("/opportunities", response_model=OpportunityTable)
def list_opportunities(
    db: DbSession,
    review_status: ReviewStatus | None = None,
    priority: Priority | None = None,
    min_confidence: Annotated[float | None, Query(ge=0, le=1)] = None,
    product_id: uuid.UUID | None = None,
    company_id: uuid.UUID | None = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
    sort: Annotated[str, Query(pattern="^(" + "|".join(SORTS) + ")$")] = "priority",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OpportunityTable:
    """Opportunity hypotheses. Default sort: still to review first, then by priority score."""
    items, total, counts = OpportunityService(db).table(
        review_status=review_status,
        priority=priority,
        min_confidence=min_confidence,
        product_id=product_id,
        company_id=company_id,
        search=search,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return OpportunityTable(
        items=[OpportunityRead.model_validate(o) for o in items],
        total=total,
        limit=limit,
        offset=offset,
        status_counts=counts,
    )


@router.get("/opportunities/{opportunity_id}", response_model=OpportunityRead)
def get_opportunity(opportunity_id: uuid.UUID, db: DbSession) -> OpportunityRead:
    return OpportunityRead.model_validate(OpportunityService(db).get(opportunity_id))


@router.patch("/opportunities/{opportunity_id}", response_model=OpportunityRead)
def edit_opportunity(
    opportunity_id: uuid.UUID, body: OpportunityUpdate, db: DbSession, actor: Actor
) -> OpportunityRead:
    item = OpportunityService(db).edit(
        opportunity_id, body.model_dump(exclude_unset=True, exclude_none=True), actor=actor
    )
    return OpportunityRead.model_validate(item)


@router.post("/opportunities/{opportunity_id}/review", response_model=OpportunityRead)
def review_opportunity(
    opportunity_id: uuid.UUID, body: OpportunityReview, db: DbSession, actor: Actor
) -> OpportunityRead:
    """Accept, reject (with a reason), ask for more information, or reset to pending review."""
    item = OpportunityService(db).review(
        opportunity_id,
        status=ReviewStatus(body.status),
        rejection_reason=body.rejection_reason,
        notes=body.notes,
        actor=actor,
    )
    return OpportunityRead.model_validate(item)
