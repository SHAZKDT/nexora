import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import JSONType, str_enum
from app.models.enums import JobStatus


class UploadedFile(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A spreadsheet uploaded by a salesperson. The bytes live in the uploads volume."""

    __tablename__ = "uploaded_files"

    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    # Path relative to STORAGE_ROOT/uploads; never derived from the user-supplied name.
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
    """Turning one uploaded file into companies; counts let salespeople see what happened to every row."""

    __tablename__ = "import_jobs"

    uploaded_file_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("uploaded_files.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[JobStatus] = mapped_column(
        str_enum(JobStatus, "job_status"), default=JobStatus.PENDING, nullable=False, index=True
    )
    # Spreadsheet column -> company field, e.g. {"Company": "company_name", "URL": "website"}.
    column_mapping: Mapped[dict | None] = mapped_column(JSONType)
    total_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    possible_duplicate_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Row-level problems: [{"row": 12, "error": "Invalid website"}], capped in size by the importer.
    row_errors: Mapped[list | None] = mapped_column(JSONType)
    error_message: Mapped[str | None] = mapped_column(Text)
    celery_task_id: Mapped[str | None] = mapped_column(String(64))
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    uploaded_file: Mapped[UploadedFile] = relationship(back_populates="import_jobs")
