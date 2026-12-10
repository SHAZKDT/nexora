import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_actor
from app.db.session import get_db
from app.models.enums import CompanyStatus, DuplicateStatus
from app.schemas.company import (
    CompanyCreate,
    CompanyFilters,
    CompanyPage,
    CompanyRead,
    CompanySort,
    CompanyUpdate,
    CompanyWebsiteCreate,
    CompanyWebsiteRead,
    CompanyWebsiteUpdate,
)
from app.schemas.research import CompanyResearchPage, CompanyResearchRead
from app.services.company_service import CompanyService
from app.workers.tasks.qualification import queue_company

router = APIRouter(prefix="/companies", tags=["companies"])

DbSession = Annotated[Session, Depends(get_db)]
Actor = Annotated[str, Depends(get_actor)]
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
    sort: CompanySort = CompanySort.CREATED_DESC,
    limit: Limit = 50,
    offset: Offset = 0,
) -> CompanyPage:
    filters = CompanyFilters(
        search=search.strip() if search else None,
        country=country,
        city=city,
        industry=industry,
        company_status=company_status,
        duplicate_status=duplicate_status,
        has_website=has_website,
    )
    items, total = CompanyService(db).search(filters, sort=sort, limit=limit, offset=offset)
    return CompanyPage(items=[CompanyRead.model_validate(c) for c in items], total=total, limit=limit, offset=offset)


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
