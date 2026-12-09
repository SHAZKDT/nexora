"""Upload checks, parsing and column mapping (no database)."""

import io
from pathlib import Path

import pytest

from app.core.config import Settings
from app.services.errors import InvalidFieldError
from app.services.imports import files, parsing
from app.services.imports.mapping import suggest_mapping, validate_mapping
from app.services.imports.service import safe_cell
from tests.import_files import csv_bytes, xlsx_bytes


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(database_url="sqlite://", storage_root=tmp_path, import_max_rows=5, import_max_columns=4)


def store(data: bytes, name: str, settings: Settings) -> files.StoredFile:
    return files.store_upload(io.BytesIO(data), name, settings)


def summary(data: bytes, name: str, settings: Settings) -> parsing.SheetSummary:
    stored = store(data, name, settings)
    return parsing.summarize(stored.path, stored.file_format, settings)


# ---- storing --------------------------------------------------------------------------------


def test_store_uses_generated_path_and_hashes(settings: Settings) -> None:
    stored = store(b"name\nAcme\n", "../../etc/passwd\x07.csv", settings)
    assert stored.original_filename == "passwd.csv"
    assert stored.path.is_file() and stored.path.is_relative_to(settings.uploads_dir)
    assert stored.path.name != "passwd.csv" and stored.relative_path.endswith(".csv")
    assert stored.size_bytes == 10 and len(stored.sha256) == 64
    assert not list(settings.uploads_dir.rglob("*.partial"))


@pytest.mark.parametrize(
    ("data", "name", "message"),
    [
        (b"x", "leads.pdf", "Unsupported file type"),
        (b"", "leads.csv", "empty"),
        (b"PK\x03\x04rest", "leads.csv", "Excel file saved with a .csv name"),
        (b"a,b\x00c", "leads.csv", "not a text CSV"),
        (b"just text", "leads.xlsx", "not a valid .xlsx"),
        (bytes.fromhex("D0CF11E0A1B11AE1") + b"\x00" * 100, "leads.xlsx", "password-protected"),
        (b"just text", "leads.xls", "not a valid .xls"),
    ],
)
def test_bad_files_are_rejected_and_removed(settings: Settings, data: bytes, name: str, message: str) -> None:
    with pytest.raises(files.FileRejected, match=message):
        store(data, name, settings)
    assert not [p for p in settings.uploads_dir.rglob("*") if p.is_file()]


def test_size_limit_is_enforced_while_streaming(tmp_path: Path) -> None:
    small = Settings(database_url="sqlite://", storage_root=tmp_path, import_max_file_mb=1)
    with pytest.raises(files.FileRejected, match="larger than the 1 MB"):
        files.store_upload(io.BytesIO(b"a" * (1024 * 1024 + 1)), "big.csv", small)


def test_xlsx_with_macros_is_rejected(settings: Settings) -> None:
    data = xlsx_bytes([["Company"], ["Acme"]], extra_entries={"xl/vbaProject.bin": b"\x00macro"})
    with pytest.raises(files.FileRejected, match="macros"):
        store(data, "leads.xlsx", settings)


def test_xlsx_zip_bomb_is_rejected(tmp_path: Path) -> None:
    tight = Settings(database_url="sqlite://", storage_root=tmp_path, import_max_uncompressed_mb=1)
    data = xlsx_bytes([["Company"], ["Acme"]], extra_entries={"xl/media/filler.bin": b"\x00" * (3 * 1024 * 1024)})
    assert len(data) < 100_000  # tiny on disk, huge unpacked
    with pytest.raises(files.FileRejected, match="too large when unpacked"):
        files.store_upload(io.BytesIO(data), "leads.xlsx", tight)


# ---- parsing --------------------------------------------------------------------------------


def test_csv_detects_delimiter_bom_and_handles_ragged_rows(settings: Settings) -> None:
    text = "﻿Company;Website;;Company\n\nAcme;acme.com\n Beta ; beta.com ;x;y;extra\n"
    result = summary(csv_bytes(text), "leads.csv", settings)
    assert result.columns == ["Company", "Website", "Column 3", "Company (2)"]
    assert result.total_rows == 2
    assert result.preview[0] == {"Company": "Acme", "Website": "acme.com", "Column 3": "", "Company (2)": ""}
    assert result.preview[1]["Company"] == "Beta"

    stored = store(csv_bytes(text), "leads.csv", settings)
    rows = list(parsing.iter_records(stored.path, "csv", result.columns))
    assert [number for number, _ in rows] == [3, 4]  # row 2 is blank


def test_csv_windows_1252_is_decoded(settings: Settings) -> None:
    result = summary("Company,City\nCafé Müller,Zürich\n".encode("cp1252"), "leads.csv", settings)
    assert result.preview[0] == {"Company": "Café Müller", "City": "Zürich"}


def test_xlsx_values_become_text_and_formulas_are_not_evaluated(settings: Settings) -> None:
    from datetime import date

    data = xlsx_bytes(
        [
            [],
            ["Company", "Employees", "Founded", "Score"],
            ["Acme", 250, date(2001, 2, 3), "=1+1"],
            ["Beta", 1.5, None, None],
        ]
    )
    result = summary(data, "leads.xlsx", settings)
    assert result.sheet_name == "Leads"
    assert result.columns == ["Company", "Employees", "Founded", "Score"]
    # The formula has no saved value: it is read as empty, never calculated.
    assert result.preview[0] == {"Company": "Acme", "Employees": "250", "Founded": "2001-02-03", "Score": ""}
    assert result.preview[1]["Employees"] == "1.5"
    stored = store(data, "leads.xlsx", settings)
    assert [n for n, _ in parsing.iter_records(stored.path, "xlsx", result.columns)] == [3, 4]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("\n\n", "no rows"),
        ("Company,Website\n", "no data rows"),
        ("Company\n" + "x\n" * 6, "more than 5 rows"),
        ("a,b,c,d,e\n1,2,3,4,5\n", "more than 4 columns"),
    ],
)
def test_row_and_column_limits(settings: Settings, text: str, message: str) -> None:
    with pytest.raises(files.FileRejected, match=message):
        summary(csv_bytes(text), "leads.csv", settings)


def test_cell_to_text() -> None:
    from datetime import datetime

    assert parsing.cell_to_text(None) == ""
    assert parsing.cell_to_text(12345.0) == "12345"
    assert parsing.cell_to_text(float("nan")) == ""
    assert parsing.cell_to_text(True) == "TRUE"
    assert parsing.cell_to_text(datetime(2020, 1, 2, 13, 5)) == "2020-01-02 13:05:00"
    assert parsing.cell_to_text("  padded ") == "padded"


# ---- mapping --------------------------------------------------------------------------------


def test_suggest_mapping_from_common_headers() -> None:
    columns = ["Account Name", "URL", "Sector", "HQ Country", "Town", "LinkedIn Profile", "Comments", "Revenue"]
    assert suggest_mapping(columns) == {
        "company_name": "Account Name",
        "website": "URL",
        "industry": "Sector",
        "country": "HQ Country",
        "city": "Town",
        "linkedin_url": "LinkedIn Profile",
        "notes": "Comments",
    }
    assert suggest_mapping(["Company", "Company Website"]) == {"company_name": "Company", "website": "Company Website"}
    assert suggest_mapping(["foo", "bar"]) == {}


@pytest.mark.parametrize(
    ("mapping", "message"),
    [
        ({"website": "URL"}, "company name"),
        ({"company_name": "Nope"}, "not in the file"),
        ({"company_name": "Name", "revenue": "URL"}, "Unknown field"),
        ({"company_name": "Name", "notes": "Name"}, "only one field"),
    ],
)
def test_validate_mapping_errors(mapping: dict, message: str) -> None:
    with pytest.raises(InvalidFieldError, match=message):
        validate_mapping(mapping, ["Name", "URL"])


def test_validate_mapping_drops_skipped_fields() -> None:
    assert validate_mapping({"company_name": "Name", "website": None, "city": ""}, ["Name"]) == {"company_name": "Name"}


def test_safe_cell_neutralizes_formulas() -> None:
    assert safe_cell('=HYPERLINK("http://evil")') == '\'=HYPERLINK("http://evil")'
    assert safe_cell("+1") == "'+1" and safe_cell("@SUM(A1)") == "'@SUM(A1)"
    assert safe_cell("Acme") == "Acme" and safe_cell(None) == ""


def test_xls_is_read_via_pandas(tmp_path: Path) -> None:
    # Fixture written once with xlwt (modern libraries can no longer write .xls).
    fixture = Path(__file__).parent / "fixtures" / "old_leads.xls"
    result = summary(fixture.read_bytes(), "old_leads.xls", Settings(database_url="sqlite://", storage_root=tmp_path))
    assert result.sheet_name == "Old Leads"
    assert result.columns == ["Company", "Web Site", "Country", "Employees", "Since"]
    assert result.total_rows == 3
    assert result.preview[0] == {
        "Company": "Legacy Traders Ltd",
        "Web Site": "legacy-traders.co.uk",
        "Country": "UK",
        "Employees": "42",
        "Since": "1999-12-31",
    }
    assert result.preview[1]["Company"] == "" and result.preview[2]["Employees"] == "7.5"
    assert suggest_mapping(result.columns) == {"company_name": "Company", "website": "Web Site", "country": "Country"}
