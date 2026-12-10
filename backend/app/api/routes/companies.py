import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_actor, get_current_user
from app.core.permissions import Permission, permissions_for
from app.db.session import get_db
from app.models.enums import CompanyStatus, DuplicateStatus
from app.schemas.company import (
    BulkRequest,
    BulkResult,
    CompanyCreate,
    CompanyFacets,
    CompanyFilters,
    CompanyListItem,
    CompanyPage,
    CompanyRead,
    CompanySort,
    CompanyUpdate,
    CompanyWebsiteCreate,
    CompanyWebsiteRead,
    CompanyWebsiteUpdate,
)
from app.schemas.research import CompanyResearchPage, CompanyResearchRead
from app.services import bulk_actions as bulk
from app.services import company_overview as overview
from app.services.auth_service import CurrentUser, Forbidden
from app.services.company_service import CompanyService
from app.workers.tasks.qualification import queue_company

router = APIRouter(prefix="/companies", tags=["companies"])

DbSession = Annotated[Session, Depends(get_db)]
Actor = Annotated[str, Depends(get_actor)]
CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]

_ERRORS = {
    404: {"description": "Company not found"},
    409: {"description": "Another active company already uses this website domain"},
    422: {"description": "Invalid field (e.g. website or LinkedIn URL)"},
}


@router.post("", response_model=CompanyRead, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
def create_company(payload: CompanyCreate, db: DbSession, actor: Actor) -> CompanyRead:
    """Create a company.

    Same website domain as an existing company: refused with 409 and the existing company's id.
    Same normalized name (same or unknown country): created, flagged `possible_duplicate` for review.
    """
    company = CompanyService(db).create(payload, actor=actor)
    queue_company(company.id)
    return CompanyRead.model_validate(company)


@router.get("", response_model=CompanyPage)
def list_companies(
    db: DbSession,
    search: Annotated[str | None, Query(max_length=200, description="Name or domain contains")] = None,
    country: Annotated[str | None, Query(max_length=100)] = None,
    city: Annotated[str | None, Query(max_length=100)] = None,
    industry: Annotated[str | None, Query(max_length=255)] = None,
    company_status: CompanyStatus | None = None,
    duplicate_status: DuplicateStatus | None = None,
    has_website: bool | None = None,
    research_status: Annotated[
        Literal["in_progress", "researched", "failed", "crawled", "not_started"] | None, Query()
    ] = None,
    opportunity_status: Annotated[Literal["to_review", "accepted", "rejected", "none"] | None, Query()] = None,
    qualification_status: Annotated[
        Literal["strong_fit", "potential_fit", "weak_fit", "disqualified", "needs_review", "not_scored"] | None,
        Query(),
    ] = None,
    min_icp_score: Annotated[float | None, Query(ge=0, le=100)] = None,
    max_icp_score: Annotated[float | None, Query(ge=0, le=100)] = None,
    sort: CompanySort = CompanySort.CREATED_DESC,
    limit: Limit = 50,
    offset: Offset = 0,
) -> CompanyPage:
    """Companies with their research, ICP and opportunity status; filter and sort on any of them."""
    filters = CompanyFilters(
        search=search.strip() if search else None,
        country=country,
        city=city,
        industry=industry,
        company_status=company_status,
        duplicate_status=duplicate_status,
        has_website=has_website,
        research_status=research_status,
        opportunity_status=opportunity_status,
        qualification_status=qualification_status,
        min_icp_score=min_icp_score,
        max_icp_score=max_icp_score,
    )
    items, total = CompanyService(db).search(filters, sort=sort, limit=limit, offset=offset)
    status = overview.summaries(db, [c.id for c in items])
    return CompanyPage(
        items=[
            CompanyListItem.model_validate({**CompanyRead.model_validate(c).model_dump(), **status.get(c.id, {})})
            for c in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/facets", response_model=CompanyFacets)
def company_facets(db: DbSession) -> CompanyFacets:
    """Distinct industries, countries and cities (for filter menus) and counts per research status."""
    return CompanyFacets(**overview.facets(db))


@router.post("/bulk", response_model=BulkResult)
def bulk_action(body: BulkRequest, db: DbSession, user: CurrentUserDep) -> BulkResult:
    """Run one action on many companies. Each company succeeds or is skipped with a reason."""
    if body.action == "delete" and Permission.DELETE_COMPANIES not in permissions_for(user.role):
        raise Forbidden("Your role does not allow deleting companies.", reason="forbidden")
    return BulkResult(results=bulk.run(db, body.action, body.company_ids, actor=user.email))


@router.get("/{company_id}", response_model=CompanyRead, responses=_ERRORS)
def get_company(company_id: uuid.UUID, db: DbSession) -> CompanyRead:
    return CompanyRead.model_validate(CompanyService(db).get(company_id))


@router.patch("/{company_id}", response_model=CompanyRead, responses=_ERRORS)
def update_company(company_id: uuid.UUID, payload: CompanyUpdate, db: DbSession, actor: Actor) -> CompanyRead:
    """Change only the fields sent. `website` replaces the primary website (the old one is kept
    as secondary). `duplicate_status: "reviewed_distinct"` records that a person checked a
    possible duplicate and found a different company."""
    company = CompanyService(db).update(company_id, payload, actor=actor)
    queue_company(company.id)  # supplied facts may change its qualification
    return CompanyRead.model_validate(company)


@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_ERRORS)
def delete_company(company_id: uuid.UUID, db: DbSession, actor: Actor) -> Response:
    """Soft delete: the company disappears from the API and duplicate checks; history is kept."""
    CompanyService(db).delete(company_id, actor=actor)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{company_id}/research", response_model=CompanyResearchPage, responses=_ERRORS)
def list_company_research(
    company_id: uuid.UUID, db: DbSession, limit: Limit = 20, offset: Offset = 0
) -> CompanyResearchPage:
    """Research results for the company, newest first. Empty until research runs (Phase 5)."""
    items, total = CompanyService(db).list_research(company_id, limit=limit, offset=offset)
    return CompanyResearchPage(
        company_id=company_id,
        items=[CompanyResearchRead.model_validate(r) for r in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{company_id}/websites", response_model=CompanyWebsiteRead, status_code=status.HTTP_201_CREATED, responses=_ERRORS
)
def add_website(
    company_id: uuid.UUID, payload: CompanyWebsiteCreate, db: DbSession, actor: Actor
) -> CompanyWebsiteRead:
    return CompanyWebsiteRead.model_validate(CompanyService(db).add_website(company_id, payload, actor=actor))


@router.patch("/{company_id}/websites/{website_id}", response_model=CompanyWebsiteRead, responses=_ERRORS)
def update_website(
    company_id: uuid.UUID, website_id: uuid.UUID, payload: CompanyWebsiteUpdate, db: DbSession, actor: Actor
) -> CompanyWebsiteRead:
    return CompanyWebsiteRead.model_validate(
        CompanyService(db).update_website(company_id, website_id, payload, actor=actor)
    )


@router.delete("/{company_id}/websites/{website_id}", status_code=status.HTTP_204_NO_CONTENT, responses=_ERRORS)
def remove_website(company_id: uuid.UUID, website_id: uuid.UUID, db: DbSession, actor: Actor) -> Response:
    CompanyService(db).remove_website(company_id, website_id, actor=actor)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
