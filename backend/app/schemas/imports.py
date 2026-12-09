import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.models.enums import ImportIssueType, ImportStatus


class TargetField(BaseModel):
    field: str
    required: bool


class ImportFileInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    original_filename: str
    size_bytes: int
    sha256: str


class ImportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: ImportStatus
    file_format: str
    sheet_name: str | None
    uploaded_file: ImportFileInfo
    detected_columns: list[str] | None
    # While awaiting confirmation this is the suggested mapping; afterwards the one used.
    column_mapping: dict[str, str] | None
    total_rows: int
    processed_rows: int
    created_rows: int
    duplicate_rows: int
    possible_duplicate_rows: int
    error_rows: int
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def progress_percent(self) -> int:
        if self.status == ImportStatus.COMPLETED:
            return 100
        return int(self.processed_rows * 100 / self.total_rows) if self.total_rows else 0


class ImportDetail(ImportRead):
    # First rows of the file, shown while choosing the column mapping.
    preview_rows: list[dict[str, str]] | None = None
    target_fields: list[TargetField] = []


class ImportPage(BaseModel):
    items: list[ImportRead]
    total: int
    limit: int
    offset: int


class ImportConfirm(BaseModel):
    """Company field -> file column. company_name is required; omit or null a field to skip it."""

    column_mapping: dict[str, str | None] = Field(
        ..., examples=[{"company_name": "Account Name", "website": "URL", "country": "Country"}]
    )


class ImportIssueRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    row_number: int
    issue_type: ImportIssueType
    field: str | None
    message: str
    row_data: dict[str, str | None] | None
    company_id: uuid.UUID | None
    related_company_id: uuid.UUID | None


class ImportIssuePage(BaseModel):
    import_id: uuid.UUID
    items: list[ImportIssueRead]
    total: int
    limit: int
    offset: int
