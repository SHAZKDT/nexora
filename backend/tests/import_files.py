"""Builders for spreadsheet files used in tests."""

import io
import zipfile
from datetime import date

from openpyxl import Workbook


def csv_bytes(text: str, encoding: str = "utf-8") -> bytes:
    return text.encode(encoding)


def xlsx_bytes(
    rows: list[list[object]],
    *,
    title: str = "Leads",
    extra_entries: dict[str, bytes] | None = None,
    formulas_as_text: bool = False,
) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title
    for row in rows:
        sheet.append(row)
    if formulas_as_text:  # store "=..." as typed text, the way a pasted value would be
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    cell.data_type = "s"
    buffer = io.BytesIO()
    workbook.save(buffer)
    data = buffer.getvalue()
    if not extra_entries:
        return data
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            dst.writestr(info, src.read(info))
        for name, payload in extra_entries.items():
            dst.writestr(name, payload)
    return out.getvalue()


LEADS_HEADER = ["Company Name", "Website", "Industry", "Country", "City", "LinkedIn", "Notes", "Founded"]


def leads_workbook() -> bytes:
    """A realistic sales file: good rows, bad rows, duplicates and spreadsheet quirks."""
    return xlsx_bytes(
        [
            LEADS_HEADER,
            [
                "Acme Logistics GmbH",
                "www.acme-logistics.de",
                "Logistics",
                "Germany",
                "Hamburg",
                "linkedin.com/company/acme-logistics",
                "Met at fair",
                1998,
            ],
            ["Blue Sky Ltd", "bluesky.co.uk", "Software", "UK", "London", None, None, date(2010, 5, 1)],
            [None, "noname.com", "Retail", "France", None, None, None, None],  # missing name
            ["Broken URL Inc", "javascript:alert(1)", None, "US", None, None, None, None],  # invalid website
            [
                "Bad LinkedIn Co",
                None,
                None,
                "US",
                None,
                "https://example.com/company/x",
                None,
                None,
            ],  # invalid LinkedIn
            [None, None, None, None, None, None, None, None],  # blank row: skipped silently
            ["Existing Corp Again", "https://existing.com/about", None, None, None, None, None, None],  # domain in DB
            ["Acme Duplicate", "acme-logistics.de", None, None, None, None, None, None],  # domain earlier in file
            ["Blue Sky Limited", None, None, "uk", None, None, '=HYPERLINK("http://evil")', None],  # same name
            ["Gamma Foods", "gammafoods.es", "Food", "Spain", "Madrid", None, None, None],
        ],
        formulas_as_text=True,
    )
