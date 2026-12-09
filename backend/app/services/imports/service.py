"""Import workflow: upload -> preview -> confirm mapping -> background import -> issue report.

Imported companies are never crawled or researched automatically.
"""

import csv
import io
import logging
import uuid
from collections.abc import Iterator
from typing import BinaryIO

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.db.base import utcnow
from app.models.enums import DuplicateStatus, ImportIssueType, ImportStatus, WebsiteSource
from app.models.imports import ImportJob, ImportRowIssue, UploadedFile
from app.repositories.audit_repository import AuditRepository
from app.schemas.company import CompanyCreate
from app.services.company_service import CompanyService
from app.services.errors import ConflictError, InvalidFieldError, NotFoundError
from app.services.imports import files, parsing
from app.services.imports.mapping import TARGET_FIELDS, suggest_mapping, validate_mapping

logger = logging.getLogger(__name__)

_MAX_STORED_VALUE = 500
# Characters that make spreadsheet apps treat a cell as a formula (CSV/formula injection).
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _clip(value: str | None) -> str | None:
    return value[:_MAX_STORED_VALUE] if value else value


def safe_cell(value: object) -> str:
    """Make a value inert in Excel/Sheets: a leading formula character gets a quote prefix."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


class ImportService:
    def __init__(self, session: Session, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.audit = AuditRepository(session)

    # ---- queries ---------------------------------------------------------------------------

    def get(self, import_id: uuid.UUID) -> ImportJob:
        job = self.session.scalars(
            select(ImportJob).options(selectinload(ImportJob.uploaded_file)).where(ImportJob.id == import_id)
        ).first()
        if job is None:
            raise NotFoundError("Import not found", import_id=import_id)
        return job

    def file_path(self, job: ImportJob):  # noqa: ANN201
        return self.settings.uploads_dir / job.uploaded_file.stored_path

    def preview(self, job: ImportJob) -> list[dict[str, str]]:
        return parsing.summarize(self.file_path(job), job.file_format, self.settings).preview

    def search(self, *, status: ImportStatus | None, limit: int, offset: int) -> tuple[list[ImportJob], int]:
        stmt = select(ImportJob)
        if status:
            stmt = stmt.where(ImportJob.status == status)
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = self.session.scalars(
            stmt.options(selectinload(ImportJob.uploaded_file))
            .order_by(ImportJob.created_at.desc(), ImportJob.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return list(items), total

    def _issues_query(self, import_id: uuid.UUID, issue_type: ImportIssueType | None):  # noqa: ANN202
        stmt = select(ImportRowIssue).where(ImportRowIssue.import_job_id == import_id)
        if issue_type:
            stmt = stmt.where(ImportRowIssue.issue_type == issue_type)
        return stmt

    def issues(
        self, import_id: uuid.UUID, *, issue_type: ImportIssueType | None, limit: int, offset: int
    ) -> tuple[list[ImportRowIssue], int]:
        self.get(import_id)
        stmt = self._issues_query(import_id, issue_type)
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = self.session.scalars(
            stmt.order_by(ImportRowIssue.row_number, ImportRowIssue.id).limit(limit).offset(offset)
        ).all()
        return list(items), total

    def issue_report_csv(self, import_id: uuid.UUID, issue_type: ImportIssueType | None) -> Iterator[str]:
        """Stream the issue report as CSV, safe to open in Excel."""
        job = self.get(import_id)
        columns = [field for field in TARGET_FIELDS if field in (job.column_mapping or {})]
        header = ["row_number", "issue_type", "field", "message", "company_id", "related_company_id", *columns]
        stmt = self._issues_query(import_id, issue_type).order_by(ImportRowIssue.row_number, ImportRowIssue.id)

        buffer = io.StringIO()
        writer = csv.writer(buffer)

        def flush() -> str:
            text = buffer.getvalue()
            buffer.seek(0)
            buffer.truncate()
            return text

        buffer.write("﻿")  # BOM so Excel opens UTF-8 correctly
        writer.writerow(header)
        yield flush()
        for issue in self.session.scalars(stmt.execution_options(yield_per=500)):
            data = issue.row_data or {}
            writer.writerow(
                [
                    issue.row_number,
                    issue.issue_type.value,
                    issue.field or "",
                    safe_cell(issue.message),
                    issue.company_id or "",
                    issue.related_company_id or "",
                    *(safe_cell(data.get(c)) for c in columns),
                ]
            )
            yield flush()

    # ---- upload & confirm ------------------------------------------------------------------

    def create_from_upload(
        self, source: BinaryIO, filename: str | None, content_type: str | None, *, actor: str
    ) -> ImportJob:
        stored = files.store_upload(source, filename, self.settings)
        try:
            summary = parsing.summarize(stored.path, stored.file_format, self.settings)
        except BaseException:
            stored.path.unlink(missing_ok=True)
            raise

        uploaded = UploadedFile(
            original_filename=stored.original_filename,
            stored_path=stored.relative_path,
            content_type=(content_type or "")[:255] or None,
            size_bytes=stored.size_bytes,
            sha256=stored.sha256,
        )
        job = ImportJob(
            uploaded_file=uploaded,
            status=ImportStatus.AWAITING_CONFIRMATION,
            file_format=stored.file_format,
            sheet_name=summary.sheet_name,
            detected_columns=summary.columns,
            column_mapping=suggest_mapping(summary.columns),
            total_rows=summary.total_rows,
        )
        self.session.add(job)
        self.session.flush()
        self.audit.record(
            actor=actor,
            action="import.uploaded",
            entity_type="import",
            entity_id=str(job.id),
            details={"filename": stored.original_filename, "rows": summary.total_rows, "sha256": stored.sha256},
        )
        self.session.commit()
        logger.info("import uploaded", extra={"import_id": str(job.id), "rows": summary.total_rows})
        job.preview_rows = summary.preview  # type: ignore[attr-defined] - transient, for the response
        return job

    def confirm(self, import_id: uuid.UUID, mapping: dict[str, str | None], *, actor: str) -> ImportJob:
        job = self.get(import_id)
        if job.status != ImportStatus.AWAITING_CONFIRMATION:
            raise ConflictError(
                f"This import is already {job.status.value.replace('_', ' ')}.", status=job.status.value
            )
        job.column_mapping = validate_mapping(mapping, job.detected_columns or [])
        job.status = ImportStatus.QUEUED
        self.audit.record(
            actor=actor,
            action="import.confirmed",
            entity_type="import",
            entity_id=str(job.id),
            details={"column_mapping": job.column_mapping},
        )
        self.session.commit()
        return job

    # ---- the import itself (runs in a Celery worker) ---------------------------------------

    def run(self, import_id: uuid.UUID) -> None:
        job = self.get(import_id)
        if job.status != ImportStatus.QUEUED:
            logger.warning("import not queued; skipping", extra={"import_id": str(job.id), "status": job.status})
            return
        job.status = ImportStatus.RUNNING
        job.started_at = utcnow()
        self.session.commit()

        actor = f"import:{job.id}"
        mapping = job.column_mapping or {}
        try:
            records = parsing.iter_records(self.file_path(job), job.file_format, job.detected_columns or [])
            for row_number, values in records:
                self._import_row(
                    job, row_number, {field: values.get(column, "") for field, column in mapping.items()}, actor
                )
                job.processed_rows += 1
                self.session.commit()  # each row is durable; progress is visible immediately
            job.status = ImportStatus.COMPLETED
        except Exception as exc:  # noqa: BLE001 - the job must end in a final state
            self.session.rollback()
            job = self.get(import_id)
            logger.exception("import failed", extra={"import_id": str(job.id)})
            job.status = ImportStatus.FAILED
            job.error_message = str(exc) if isinstance(exc, InvalidFieldError) else "The import stopped unexpectedly."
        job.finished_at = utcnow()
        self.audit.record(
            actor="system",
            action=f"import.{job.status.value}",
            entity_type="import",
            entity_id=str(job.id),
            details={
                "processed": job.processed_rows,
                "created": job.created_rows,
                "duplicates": job.duplicate_rows,
                "possible_duplicates": job.possible_duplicate_rows,
                "errors": job.error_rows,
            },
        )
        self.session.commit()
        logger.info("import finished", extra={"import_id": str(job.id), "status": job.status})

    def _import_row(self, job: ImportJob, row_number: int, raw: dict[str, str], actor: str) -> None:
        row_data = {field: _clip(value) for field, value in raw.items()}

        def issue(issue_type: ImportIssueType, message: str, **kw: object) -> None:
            self.session.add(
                ImportRowIssue(
                    import_job_id=job.id,
                    row_number=row_number,
                    issue_type=issue_type,
                    message=message[:2000],
                    row_data=row_data,
                    **kw,
                )
            )

        try:
            data = CompanyCreate(**raw)
        except ValidationError as exc:
            first = exc.errors()[0]
            field = str(first["loc"][0]) if first.get("loc") else None
            message = (
                "Company name is required" if field == "company_name" and not raw.get("company_name") else first["msg"]
            )
            job.error_rows += 1
            issue(ImportIssueType.INVALID_ROW, message, field=field)
            return

        try:
            company = CompanyService(self.session).create(data, actor=actor, source=WebsiteSource.UPLOADED)
        except InvalidFieldError as exc:
            job.error_rows += 1
            issue(ImportIssueType.INVALID_ROW, exc.message, field=exc.extra.get("field"))
            return
        except ConflictError as exc:
            job.duplicate_rows += 1
            existing = exc.extra.get("existing_company_id")
            issue(ImportIssueType.DUPLICATE, exc.message, field="website", company_id=existing)
            return

        job.created_rows += 1
        if company.duplicate_status == DuplicateStatus.POSSIBLE_DUPLICATE:
            job.possible_duplicate_rows += 1
            other = company.possible_duplicate_of
            issue(
                ImportIssueType.POSSIBLE_DUPLICATE,
                f"Imported, but may be the same company as {other.company_name if other else 'an existing company'}",
                field="company_name",
                company_id=company.id,
                related_company_id=company.possible_duplicate_of_id,
            )


def target_fields() -> list[dict[str, object]]:
    return [{"field": field, "required": required} for field, required in TARGET_FIELDS.items()]
