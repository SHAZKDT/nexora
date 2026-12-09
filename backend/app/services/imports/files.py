"""Receiving and checking uploaded spreadsheets.

The upload is streamed to disk in chunks (never held in memory whole), hashed, and checked:
the content must match the extension, .xlsx files must not contain macros or be encrypted, and
their unpacked size is capped against zip bombs. Nothing in a file is ever executed.
"""

import hashlib
import os
import uuid
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO

from app.core.config import Settings
from app.services.errors import InvalidFieldError

CHUNK_SIZE = 1024 * 1024
FORMATS = {".csv": "csv", ".xlsx": "xlsx", ".xls": "xls"}
_OLE2_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")
_ZIP_MAGIC = b"PK\x03\x04"


class FileRejected(InvalidFieldError):
    def __init__(self, message: str) -> None:
        super().__init__("file", message)


@dataclass(frozen=True)
class StoredFile:
    path: Path  # absolute
    relative_path: str  # relative to the uploads directory
    original_filename: str
    file_format: str
    size_bytes: int
    sha256: str


def safe_display_name(filename: str | None) -> str:
    """The user's file name, for display only: no directories, no control characters, bounded length."""
    name = os.path.basename((filename or "").replace("\\", "/")).strip()
    name = "".join(ch for ch in name if ch.isprintable())
    return (name or "upload")[:255]


def detect_format(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in FORMATS:
        raise FileRejected("Unsupported file type. Upload a .csv, .xlsx or .xls file.")
    return FORMATS[ext]


def store_upload(source: BinaryIO, filename: str | None, settings: Settings) -> StoredFile:
    """Stream the upload into the uploads directory under a generated name, enforcing the size limit."""
    display_name = safe_display_name(filename)
    file_format = detect_format(display_name)
    now = datetime.now(UTC)
    relative = f"{now:%Y}/{now:%m}/{uuid.uuid4().hex}.{file_format}"
    final_path = settings.uploads_dir / relative
    final_path.parent.mkdir(parents=True, exist_ok=True)
    partial = final_path.with_suffix(final_path.suffix + ".partial")

    limit = settings.import_max_file_bytes
    digest = hashlib.sha256()
    size = 0
    try:
        with partial.open("wb") as out:
            while chunk := source.read(CHUNK_SIZE):
                size += len(chunk)
                if size > limit:
                    raise FileRejected(f"File is larger than the {settings.import_max_file_mb} MB limit.")
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise FileRejected("The file is empty.")
        check_content(partial, file_format, settings)
        partial.replace(final_path)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    return StoredFile(final_path, relative, display_name, file_format, size, digest.hexdigest())


def check_content(path: Path, file_format: str, settings: Settings) -> None:
    with path.open("rb") as fh:
        head = fh.read(8)
    if file_format == "xlsx":
        _check_xlsx(path, head, settings)
    elif file_format == "xls":
        if head != _OLE2_MAGIC:
            raise FileRejected("This is not a valid .xls file.")
    else:
        if head.startswith(_ZIP_MAGIC) or head == _OLE2_MAGIC:
            raise FileRejected("This looks like an Excel file saved with a .csv name. Upload it as .xlsx or .xls.")
        with path.open("rb") as fh:
            if b"\x00" in fh.read(64 * 1024):
                raise FileRejected("This is not a text CSV file.")


def _check_xlsx(path: Path, head: bytes, settings: Settings) -> None:
    if head == _OLE2_MAGIC:
        # Encrypted (password-protected) .xlsx files are stored in an OLE2 container.
        raise FileRejected(
            "The file is password-protected or in the old .xls format. Remove the password and save as .xlsx."
        )
    if not head.startswith(_ZIP_MAGIC):
        raise FileRejected("This is not a valid .xlsx file.")
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
    except zipfile.BadZipFile as exc:
        raise FileRejected("This is not a valid .xlsx file.") from exc

    names = {info.filename for info in infos}
    if "xl/workbook.xml" not in names or "[Content_Types].xml" not in names:
        raise FileRejected("This is not a valid .xlsx file.")
    if any(name.lower().endswith("vbaproject.bin") for name in names):
        raise FileRejected(
            "The file contains macros. Macros are never run here: save it as a macro-free .xlsx and upload again."
        )
    if any(info.flag_bits & 0x1 for info in infos):
        raise FileRejected("The file is encrypted. Remove the password and upload again.")
    unpacked = sum(info.file_size for info in infos)
    if unpacked > settings.import_max_uncompressed_mb * 1024 * 1024:
        raise FileRejected("The workbook is too large when unpacked.")
