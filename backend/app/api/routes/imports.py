import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_actor
from app.db.session import get_db
from app.models.enums import ImportIssueType, ImportStatus
from app.schemas.imports import (
    ImportConfirm,
    ImportDetail,
    ImportIssuePage,
    ImportIssueRead,
    ImportPage,
    ImportRead,
    TargetField,
)
from app.services.errors import ServiceError
from app.services.imports.service import ImportService, target_fields
from app.workers.tasks.imports import run_import

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/imports", tags=["imports"])

DbSession = Annotated[Session, Depends(get_db)]
Actor = Annotated[str, Depends(get_actor)]

_ERRORS = {
    404: {"description": "Import not found"},
    409: {"description": "Import is not awaiting confirmation"},
    413: {"description": "File larger than the upload limit"},
    422: {"description": "File rejected or invalid column mapping"},
}


class ServiceUnavailable(ServiceError):
    status_code = 503


def _detail(job, preview: list[dict[str, str]] | None = None) -> ImportDetail:  # noqa: ANN001
    return ImportDetail.model_validate(job).model_copy(
        update={"preview_rows": preview, "target_fields": [TargetField(**f) for f in target_fields()]}
    )


@router.post("", response_model=ImportDetail, status_code=status.HTTP_201_CREATED, responses=_ERRORS)
def upload_import(db: DbSession, actor: Actor, file: Annotated[UploadFile, File()]) -> ImportDetail:
    """Upload a .csv, .xlsx or .xls file. Returns the detected columns, a suggested column mapping
    and the first rows. Nothing is imported until the mapping is confirmed."""
    job = ImportService(db).create_from_upload(file.file, file.filename, file.content_type, actor=actor)
    return _detail(job, job.preview_rows)  # type: ignore[attr-defined]


@router.post("/{import_id}/confirm", response_model=ImportRead, status_code=status.HTTP_202_ACCEPTED, responses=_ERRORS)
def confirm_import(import_id: uuid.UUID, payload: ImportConfirm, db: DbSession, actor: Actor) -> ImportRead:
    """Confirm the column mapping and start the import in the background."""
    service = ImportService(db)
    job = service.confirm(import_id, payload.column_mapping, actor=actor)
    try:
        job.celery_task_id = run_import.delay(str(job.id)).id
    except Exception as exc:  # noqa: BLE001 - broker down: leave a clear final state
        logger.exception("could not queue import", extra={"import_id": str(job.id)})
        job.status = ImportStatus.FAILED
        job.error_message = "The background worker queue is unavailable. Upload the file again later."
        db.commit()
        raise ServiceUnavailable(job.error_message) from exc
    db.commit()
    return ImportRead.model_validate(job)


@router.get("", response_model=ImportPage)
def list_imports(
    db: DbSession,
    status_filter: Annotated[ImportStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ImportPage:
    """Import history, newest first."""
    items, total = ImportService(db).search(status=status_filter, limit=limit, offset=offset)
    return ImportPage(items=[ImportRead.model_validate(j) for j in items], total=total, limit=limit, offset=offset)


@router.get("/{import_id}", response_model=ImportDetail, responses=_ERRORS)
def get_import(import_id: uuid.UUID, db: DbSession) -> ImportDetail:
    """Status, progress and counts. While awaiting confirmation, also the first rows of the file."""
    service = ImportService(db)
    job = service.get(import_id)
    preview = service.preview(job) if job.status == ImportStatus.AWAITING_CONFIRMATION else None
    return _detail(job, preview)


@router.get(
    "/{import_id}/errors", response_model=ImportIssuePage, responses={**_ERRORS, 200: {"content": {"text/csv": {}}}}
)
def get_import_errors(
    import_id: uuid.UUID,
    db: DbSession,
    issue_type: ImportIssueType | None = None,
    format: Annotated[str, Query(pattern="^(json|csv)$")] = "json",  # noqa: A002
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):  # noqa: ANN201
    """Rows that were not imported (invalid_row, duplicate) or imported with a warning
    (possible_duplicate). `format=csv` downloads the full report."""
    service = ImportService(db)
    if format == "csv":
        job = service.get(import_id)
        stem = job.uploaded_file.original_filename.rsplit(".", 1)[0][:80] or "import"
        safe_stem = "".join(c if c.isalnum() or c in "-_ " else "_" for c in stem).strip() or "import"
        return StreamingResponse(
            service.issue_report_csv(import_id, issue_type),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_stem} - import issues.csv"'},
        )
    items, total = service.issues(import_id, issue_type=issue_type, limit=limit, offset=offset)
    return ImportIssuePage(
        import_id=import_id,
        items=[ImportIssueRead.model_validate(i) for i in items],
        total=total,
        limit=limit,
        offset=offset,
    )
