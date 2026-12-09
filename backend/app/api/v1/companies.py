import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_actor
from app.db.session import get_db
from app.schemas.company import CompanyCreate, CompanyPage, CompanyRead
from app.services.company_service import CompanyService, DuplicateCompanyError
from app.services.normalization import InvalidURLError

router = APIRouter(prefix="/companies", tags=["companies"])

DbSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=CompanyPage)
def list_companies(
    db: DbSession,
    search: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CompanyPage:
    items, total = CompanyService(db).list(search=search, limit=limit, offset=offset)
    return CompanyPage(items=[CompanyRead.model_validate(c) for c in items], total=total, limit=limit, offset=offset)


@router.post("", response_model=CompanyRead, status_code=status.HTTP_201_CREATED)
def create_company(payload: CompanyCreate, db: DbSession, actor: Annotated[str, Depends(get_actor)]) -> CompanyRead:
    try:
        company = CompanyService(db).create(payload, actor=actor)
    except InvalidURLError as exc:
        raise HTTPException(422, detail={"field": "website", "message": str(exc)}) from exc
    except DuplicateCompanyError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail={"message": exc.reason, "existing_company_id": str(exc.existing.id)}
        ) from exc
    return CompanyRead.model_validate(company)


@router.get("/{company_id}", response_model=CompanyRead)
def get_company(company_id: uuid.UUID, db: DbSession) -> CompanyRead:
    company = CompanyService(db).get(company_id)
    if company is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Company not found")
    return CompanyRead.model_validate(company)
