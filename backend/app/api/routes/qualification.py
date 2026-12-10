import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_actor
from app.db.session import get_db
from app.models.enums import QualificationStatus
from app.schemas.qualification import (
    CompanyQualification,
    ICPCreate,
    ICPRead,
    ProductCreate,
    ProductRead,
    ProductUpdate,
    QualificationRead,
    QualificationRow,
    QualificationTable,
)
from app.services.company_service import CompanyService
from app.services.errors import NotFoundError
from app.services.qualification_service import QualificationService
from app.workers.tasks import qualification as tasks

router = APIRouter(tags=["icp and qualification"])

DbSession = Annotated[Session, Depends(get_db)]
Actor = Annotated[str, Depends(get_actor)]

# Until accounts exist (a later phase) anyone using the app can change the ICP; every change is
# audited with the acting identity.


# ---- ICP versions ------------------------------------------------------------------------------


@router.get("/icp", response_model=list[ICPRead])
def list_icp_versions(db: DbSession) -> list[ICPRead]:
    """All ICP versions, newest first per name."""
    return [ICPRead.model_validate(i) for i in QualificationService(db).list_icps()]


@router.get("/icp/active", response_model=ICPRead, responses={404: {"description": "No ICP configured yet"}})
def get_active_icp(db: DbSession) -> ICPRead:
    icp = QualificationService(db).active_icp()
    if icp is None:
        raise NotFoundError("No ICP is active yet", reason="no_active_icp")
    return ICPRead.model_validate(icp)


@router.get("/icp/{icp_id}", response_model=ICPRead)
def get_icp_version(icp_id: uuid.UUID, db: DbSession) -> ICPRead:
    return ICPRead.model_validate(QualificationService(db).get_icp(icp_id))


@router.post("/icp", response_model=ICPRead, status_code=status.HTTP_201_CREATED)
def create_icp_version(payload: ICPCreate, db: DbSession, actor: Actor) -> ICPRead:
    """Save the ICP as a new version. When activated, every company is re-scored in the background."""
    icp = QualificationService(db).create_icp(
        name=payload.name,
        criteria=payload.criteria,
        description=payload.description,
        change_note=payload.change_note,
        activate=payload.activate,
        actor=actor,
    )
    if icp.is_active:
        tasks.queue_recalculation()
    return ICPRead.model_validate(icp)


@router.post("/icp/{icp_id}/activate", response_model=ICPRead)
def activate_icp_version(icp_id: uuid.UUID, db: DbSession, actor: Actor) -> ICPRead:
    """Make an existing version active (e.g. roll back) and re-score every company."""
    icp = QualificationService(db).activate_icp(icp_id, actor=actor)
    tasks.queue_recalculation()
    return ICPRead.model_validate(icp)


# ---- our products and services -------------------------------------------------------------------


@router.get("/products", response_model=list[ProductRead])
def list_products(db: DbSession) -> list[ProductRead]:
    """Our own products and services; product relevance is scored against the active ones."""
    return [ProductRead.model_validate(p) for p in QualificationService(db).list_products()]


@router.post("/products", response_model=ProductRead, status_code=status.HTTP_201_CREATED)
def create_product(payload: ProductCreate, db: DbSession, actor: Actor) -> ProductRead:
    product = QualificationService(db).save_product(payload.model_dump(), actor=actor)
    tasks.queue_recalculation()
    return ProductRead.model_validate(product)


@router.patch("/products/{product_id}", response_model=ProductRead)
def update_product(product_id: uuid.UUID, payload: ProductUpdate, db: DbSession, actor: Actor) -> ProductRead:
    data = payload.model_dump(exclude_unset=True)
    if data.get("name") is None:
        data.pop("name", None)
    product = QualificationService(db).save_product(data, actor=actor, product_id=product_id)
    tasks.queue_recalculation()
    return ProductRead.model_validate(product)


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(product_id: uuid.UUID, db: DbSession, actor: Actor) -> Response:
    QualificationService(db).delete_product(product_id, actor=actor)
    tasks.queue_recalculation()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- qualifications ------------------------------------------------------------------------------


@router.get("/qualifications", response_model=QualificationTable)
def list_qualifications(
    db: DbSession,
    status_filter: Annotated[QualificationStatus | None, Query(alias="status")] = None,
    min_score: Annotated[float | None, Query(ge=0, le=100)] = None,
    max_score: Annotated[float | None, Query(ge=0, le=100)] = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
    sort: Literal["best_fit", "-icp_score", "icp_score", "company_name", "-created_at", "-coverage"] = "best_fit",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> QualificationTable:
    """Each company's current qualification under the active ICP, with filters and sorting."""
    service = QualificationService(db)
    items, total, icp = service.table(
        status=status_filter,
        min_score=min_score,
        max_score=max_score,
        search=(search or "").strip() or None,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    return QualificationTable(
        icp=ICPRead.model_validate(icp) if icp else None,
        items=[QualificationRow.model_validate(q) for q in items],
        total=total,
        limit=limit,
        offset=offset,
        status_counts=service.status_counts(),
    )


@router.post("/qualifications/recalculate", status_code=status.HTTP_202_ACCEPTED)
def recalculate_qualifications() -> dict:
    """Re-score every company against the active ICP in the background."""
    tasks.queue_recalculation()
    return {"queued": True}


@router.get("/companies/{company_id}/qualification", response_model=CompanyQualification)
def get_company_qualification(company_id: uuid.UUID, db: DbSession) -> CompanyQualification:
    """The company's current qualification (score breakdown and explanation) and its history."""
    CompanyService(db).get(company_id)
    current, history = QualificationService(db).current_for_company(company_id)
    return CompanyQualification(
        company_id=company_id,
        current=QualificationRead.model_validate(current) if current else None,
        history=[QualificationRead.model_validate(q) for q in history],
    )


@router.post("/companies/{company_id}/qualify", response_model=QualificationRead)
def qualify_company(company_id: uuid.UUID, db: DbSession) -> QualificationRead:
    """Score the company now against the active ICP (deterministic, takes milliseconds)."""
    return QualificationRead.model_validate(QualificationService(db).qualify_one(company_id))
