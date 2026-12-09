"""Reading spreadsheet rows as text, one row at a time.

- CSV: Python's streaming csv reader (exact row numbers, tolerant of ragged rows), with encoding
  (UTF-8, else Windows-1252) and delimiter (, ; tab |) detection.
- XLSX: openpyxl in read-only mode with data_only=True: rows are streamed from the zip, formulas
  are never evaluated (their last saved value is read), macros and embedded objects are ignored.
- XLS: pandas with the xlrd engine. The legacy format caps a sheet at 65,536 rows, and the file
  size limit applies, so reading the sheet at once is bounded.

All values become trimmed strings. Row numbers are those a person sees in Excel: the header row,
usually row 1, is the first non-empty row.
"""

import codecs
import csv
import math
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from app.core.config import Settings
from app.services.imports.files import FileRejected

_CSV_SAMPLE = 64 * 1024
_DELIMITERS = ",;\t|"


@dataclass
class SheetSummary:
    columns: list[str]
    preview: list[dict[str, str]]
    total_rows: int
    sheet_name: str | None


def cell_to_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time() == time(0) else value.isoformat(sep=" ")
    if isinstance(value, date | time):
        return value.isoformat()
    return str(value).strip()


# ---- raw row readers ------------------------------------------------------------------------


def detect_csv_encoding(path: Path) -> str:
    decoder = codecs.getincrementaldecoder("utf-8-sig")()
    try:
        with path.open("rb") as fh:
            while chunk := fh.read(1024 * 1024):
                decoder.decode(chunk)
            decoder.decode(b"", final=True)
        return "utf-8-sig"
    except UnicodeDecodeError:
        return "cp1252"


def detect_delimiter(sample: str) -> str:
    """The candidate (, ; tab |) that occurs most in the header line; comma if none does.

    More dependable than csv.Sniffer, which guesses wrong on rows of different lengths.
    """
    header = next((line for line in sample.splitlines() if line.strip()), "")
    counts = {d: header.count(d) for d in _DELIMITERS}
    best = max(counts, key=lambda d: (counts[d], d == ","))
    return best if counts[best] else ","


def _csv_rows(path: Path) -> Iterator[list[str]]:
    encoding = detect_csv_encoding(path)
    with path.open("r", encoding=encoding, errors="replace", newline="") as fh:
        delimiter = detect_delimiter(fh.read(_CSV_SAMPLE))
        fh.seek(0)
        try:
            for row in csv.reader(fh, delimiter=delimiter):
                yield [cell.strip() for cell in row]
        except csv.Error as exc:
            raise FileRejected(f"The CSV file could not be read: {exc}") from exc


def _xlsx_rows(path: Path) -> tuple[str | None, Iterator[list[str]]]:
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(path, read_only=True, data_only=True, keep_links=False, keep_vba=False)
    except Exception as exc:  # noqa: BLE001 - any parse failure means an unusable file
        raise FileRejected("The Excel file could not be read.") from exc
    sheet = workbook.active or workbook.worksheets[0]

    def rows() -> Iterator[list[str]]:
        try:
            for values in sheet.iter_rows(values_only=True):
                yield [cell_to_text(v) for v in values]
        finally:
            workbook.close()

    return sheet.title, rows()


def _xls_rows(path: Path) -> tuple[str | None, Iterator[list[str]]]:
    import pandas as pd

    try:
        with pd.ExcelFile(path, engine="xlrd") as book:
            name = book.sheet_names[0]
            frame = book.parse(name, header=None, dtype=object)
    except Exception as exc:  # noqa: BLE001
        raise FileRejected("The .xls file could not be read (it may be password-protected or damaged).") from exc
    return str(name), ([cell_to_text(v) for v in row] for row in frame.itertuples(index=False, name=None))


def raw_rows(path: Path, file_format: str) -> tuple[str | None, Iterator[list[str]]]:
    if file_format == "csv":
        return None, _csv_rows(path)
    if file_format == "xlsx":
        return _xlsx_rows(path)
    if file_format == "xls":
        return _xls_rows(path)
    raise ValueError(f"Unknown format {file_format}")


# ---- header, preview, records ---------------------------------------------------------------


def _header(cells: list[str]) -> list[str]:
    """Column names from the header row: blanks get a placeholder, repeats get a suffix."""
    while cells and not cells[-1]:
        cells = cells[:-1]
    columns: list[str] = []
    seen: dict[str, int] = {}
    for index, cell in enumerate(cells, start=1):
        name = cell or f"Column {index}"
        key = name.lower()
        seen[key] = seen.get(key, 0) + 1
        columns.append(name if seen[key] == 1 else f"{name} ({seen[key]})")
    return columns


def _numbered(rows: Iterator[list[str]]) -> Iterator[tuple[int, list[str]]]:
    """Row numbers as in the spreadsheet, skipping rows with no content."""
    for number, cells in enumerate(rows, start=1):
        if any(cells):
            yield number, cells


def summarize(path: Path, file_format: str, settings: Settings) -> SheetSummary:
    """Header, first rows and row count in one streaming pass; enforces row and column limits."""
    sheet_name, rows = raw_rows(path, file_format)
    numbered = _numbered(rows)
    try:
        _, header_cells = next(numbered)
    except StopIteration:
        raise FileRejected("The file has no rows.") from None
    columns = _header(header_cells)
    if len(columns) > settings.import_max_columns:
        raise FileRejected(f"The file has more than {settings.import_max_columns} columns.")

    preview: list[dict[str, str]] = []
    total = 0
    for _, cells in numbered:
        total += 1
        if total > settings.import_max_rows:
            raise FileRejected(
                f"The file has more than {settings.import_max_rows:,} rows. Split it into smaller files."
            )
        if len(preview) < settings.import_preview_rows:
            preview.append(dict(zip(columns, cells + [""] * (len(columns) - len(cells)), strict=False)))
    if total == 0:
        raise FileRejected("The file has a header row but no data rows.")
    return SheetSummary(columns, preview, total, sheet_name)


def iter_records(path: Path, file_format: str, columns: list[str]) -> Iterator[tuple[int, dict[str, str]]]:
    """(row number, {column: value}) for every data row after the header."""
    _, rows = raw_rows(path, file_format)
    numbered = _numbered(rows)
    next(numbered, None)  # header
    width = len(columns)
    for number, cells in numbered:
        cells = (cells + [""] * width)[:width]
        yield number, dict(zip(columns, cells, strict=True))
