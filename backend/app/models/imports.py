import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import JSONType, str_enum
from app.models.enums import ImportIssueType, ImportStatus


class UploadedFile(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A spreadsheet uploaded by a salesperson. The original bytes are kept in the uploads volume."""

    __tablename__ = "uploaded_files"

    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    # Path relative to STORAGE_ROOT/uploads; generated, never derived from the user-supplied name.
    stored_path: Mapped[str] = mapped_column(String(1024), nullable=False, unique=True)
    content_type: Mapped[str | None] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )

    import_jobs: Mapped[list["ImportJob"]] = relationship(back_populates="uploaded_file")

    __table_args__ = (CheckConstraint("size_bytes >= 0", name="size_non_negative"),)


class ImportJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Turning one uploaded file into companies. Counters let salespeople see what happened to every row.

    created_rows includes possible duplicates (they are imported, flagged for review);
    duplicate_rows and error_rows were not imported.
    """

    __tablename__ = "import_jobs"

    uploaded_file_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("uploaded_files.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[ImportStatus] = mapped_column(
        str_enum(ImportStatus, "import_status"), default=ImportStatus.AWAITING_CONFIRMATION, nullable=False, index=True
    )
    file_format: Mapped[str] = mapped_column(String(10), nullable=False)  # csv | xlsx | xls
    sheet_name: Mapped[str | None] = mapped_column(String(255))
    # Column headers as found in the file (deduplicated), in order.
    detected_columns: Mapped[list | None] = mapped_column(JSONType)
    # Company field -> file column, e.g. {"company_name": "Account Name", "website": "URL"}.
    column_mapping: Mapped[dict | None] = mapped_column(JSONType)
    total_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    processed_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    possible_duplicate_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    celery_task_id: Mapped[str | None] = mapped_column(String(64))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    uploaded_file: Mapped[UploadedFile] = relationship(back_populates="import_jobs")
    issues: Mapped[list["ImportRowIssue"]] = relationship(
        back_populates="import_job", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (
        CheckConstraint(
            "processed_rows >= 0 AND created_rows >= 0 AND duplicate_rows >= 0 "
            "AND possible_duplicate_rows >= 0 AND error_rows >= 0",
            name="counts_non_negative",
        ),
        Index("ix_import_jobs_created_at", "created_at"),
    )


class ImportRowIssue(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A row that was skipped (invalid, duplicate) or imported with a warning (possible duplicate)."""

    __tablename__ = "import_row_issues"

    import_job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("import_jobs.id", ondelete="CASCADE"), nullable=False
    )
    # Row number as shown in the spreadsheet (the header is row 1 when it is the first row).
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    issue_type: Mapped[ImportIssueType] = mapped_column(str_enum(ImportIssueType, "import_issue_type"), nullable=False)
    field: Mapped[str | None] = mapped_column(String(100))
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # The mapped values of the row as read from the file.
    row_data: Mapped[dict | None] = mapped_column(JSONType)
    # Duplicate: the existing company. Possible duplicate: the company that was created.
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("companies.id", ondelete="SET NULL"), index=True
    )
    # Possible duplicate: the existing company it may duplicate.
    related_company_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("companies.id", ondelete="SET NULL"), index=True
    )

    import_job: Mapped[ImportJob] = relationship(back_populates="issues")

    __table_args__ = (
        Index("ix_import_row_issues_job_type_row", "import_job_id", "issue_type", "row_number"),
        Index("ix_import_row_issues_job_row", "import_job_id", "row_number"),
    )
