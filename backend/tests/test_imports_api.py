"""Import workflow through the API: upload, preview, mapping, background run, issues and report."""

import csv
import io
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.api.routes import imports as import_routes
from app.models import AuditLog, Company, CrawlJob, ImportJob, ResearchJob, UploadedFile
from app.services.imports.service import ImportService
from tests.import_files import csv_bytes, leads_workbook

API = "/api/imports"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAPPING = {
    "company_name": "Company Name",
    "website": "Website",
    "industry": "Industry",
    "country": "Country",
    "city": "City",
    "linkedin_url": "LinkedIn",
    "notes": "Notes",
}


@pytest.fixture
def run_inline(monkeypatch, db_session):
    """Run the Celery task synchronously in the test's database session."""
    calls: list[str] = []

    def fake_delay(import_id: str):
        calls.append(import_id)
        ImportService(db_session).run(uuid.UUID(import_id))
        return SimpleNamespace(id="task-123")

    monkeypatch.setattr(import_routes.run_import, "delay", fake_delay)
    return calls


def upload(client, data: bytes = None, name: str = "leads.xlsx", content_type: str = XLSX):
    return client.post(API, files={"file": (name, data if data is not None else leads_workbook(), content_type)})


def run_leads_import(client, run_inline) -> dict:
    client.post("/api/companies", json={"company_name": "Existing Corp", "website": "existing.com"})
    job = upload(client).json()
    resp = client.post(f"{API}/{job['id']}/confirm", json={"column_mapping": MAPPING})
    assert resp.status_code == 202, resp.text
    return client.get(f"{API}/{job['id']}").json()


def test_upload_returns_preview_and_suggested_mapping(client, db_session) -> None:
    resp = upload(client)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "awaiting_confirmation"
    assert body["file_format"] == "xlsx" and body["sheet_name"] == "Leads"
    assert body["total_rows"] == 9  # the blank row is not counted
    assert body["detected_columns"][:2] == ["Company Name", "Website"]
    assert body["column_mapping"] == MAPPING  # "Founded" is not suggested for anything
    assert body["preview_rows"][0]["Company Name"] == "Acme Logistics GmbH"
    assert body["preview_rows"][0]["Founded"] == "1998"
    assert {"field": "company_name", "required": True} in body["target_fields"]
    assert body["uploaded_file"]["original_filename"] == "leads.xlsx"
    assert body["progress_percent"] == 0

    # Nothing is imported before confirmation.
    assert db_session.scalar(select(func.count()).select_from(Company)) == 0
    # The original file is stored, and the preview is available again on GET.
    stored = db_session.scalars(select(UploadedFile)).one()
    assert (ImportService(db_session).settings.uploads_dir / stored.stored_path).is_file()
    again = client.get(f"{API}/{body['id']}").json()
    assert again["preview_rows"] == body["preview_rows"]


def test_full_import_counts_and_issues(client, db_session, run_inline) -> None:
    body = run_leads_import(client, run_inline)
    assert body["status"] == "completed" and body["progress_percent"] == 100
    assert body["preview_rows"] is None
    assert (body["total_rows"], body["processed_rows"]) == (9, 9)
    # Created: Acme, Blue Sky Ltd, Blue Sky Limited (flagged), Gamma Foods.
    assert body["created_rows"] == 4 and body["possible_duplicate_rows"] == 1
    assert body["duplicate_rows"] == 2  # existing.com in DB; acme-logistics.de earlier in the file
    assert body["error_rows"] == 3  # no name, bad website, bad LinkedIn
    assert body["started_at"] and body["finished_at"]

    acme = db_session.scalars(select(Company).where(Company.primary_domain == "acme-logistics.de")).one()
    assert acme.linkedin_url == "https://www.linkedin.com/company/acme-logistics"
    assert acme.notes == "Met at fair" and acme.websites[0].source == "uploaded"

    issues = client.get(f"{API}/{body['id']}/errors").json()
    assert issues["total"] == 6
    by_row = {i["row_number"]: i for i in issues["items"]}
    assert by_row[4]["issue_type"] == "invalid_row" and by_row[4]["field"] == "company_name"
    assert by_row[4]["message"] == "Company name is required"
    assert by_row[5]["field"] == "website" and by_row[6]["field"] == "linkedin_url"
    assert by_row[8]["issue_type"] == "duplicate" and by_row[8]["company_id"]  # existing.com
    assert by_row[9]["issue_type"] == "duplicate" and by_row[9]["company_id"] == str(acme.id)
    flagged = by_row[10]
    assert flagged["issue_type"] == "possible_duplicate" and "Blue Sky Ltd" in flagged["message"]
    assert flagged["company_id"] and flagged["related_company_id"]
    assert flagged["row_data"]["notes"] == '=HYPERLINK("http://evil")'

    only_dupes = client.get(f"{API}/{body['id']}/errors", params={"issue_type": "duplicate"}).json()
    assert [i["row_number"] for i in only_dupes["items"]] == [8, 9]
    paged = client.get(f"{API}/{body['id']}/errors", params={"limit": 2, "offset": 2}).json()
    assert [i["row_number"] for i in paged["items"]] == [6, 8]

    # Imports never start research or crawling.
    assert db_session.scalar(select(func.count()).select_from(ResearchJob)) == 0
    assert db_session.scalar(select(func.count()).select_from(CrawlJob)) == 0
    actions = set(db_session.scalars(select(AuditLog.action)))
    assert {"import.uploaded", "import.confirmed", "import.completed", "company.created"} <= actions
    actors = set(db_session.scalars(select(AuditLog.actor).where(AuditLog.action == "company.created")))
    assert f"import:{body['id']}" in actors


def test_error_report_csv_is_safe_to_open(client, run_inline) -> None:
    body = run_leads_import(client, run_inline)
    resp = client.get(f"{API}/{body['id']}/errors", params={"format": "csv"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert 'filename="leads - import issues.csv"' in resp.headers["content-disposition"]
    text = resp.content.decode("utf-8")
    assert text.startswith("﻿")
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    rows = list(reader)
    assert reader.fieldnames[6:] == ["company_name", "website", "industry", "country", "city", "linkedin_url", "notes"]
    assert [r["row_number"] for r in rows] == ["4", "5", "6", "8", "9", "10"]
    assert rows[-1]["notes"] == '\'=HYPERLINK("http://evil")'  # formula neutralized
    assert rows[0]["message"] == "Company name is required"


def test_history_lists_newest_first(client, run_inline) -> None:
    first = upload(client, csv_bytes("Company\nA\n"), "a.csv", "text/csv").json()
    second = upload(client, csv_bytes("Company\nB\n"), "b.csv", "text/csv").json()
    client.post(f"{API}/{first['id']}/confirm", json={"column_mapping": {"company_name": "Company"}})
    page = client.get(API).json()
    assert [j["id"] for j in page["items"]] == [second["id"], first["id"]] and page["total"] == 2
    done = client.get(API, params={"status": "completed"}).json()
    assert [j["id"] for j in done["items"]] == [first["id"]]


def test_confirm_rules(client, run_inline) -> None:
    job = upload(client, csv_bytes("Name,URL\nAcme,acme.com\n"), "x.csv", "text/csv").json()
    assert job["column_mapping"] == {"company_name": "Name", "website": "URL"}
    bad = client.post(f"{API}/{job['id']}/confirm", json={"column_mapping": {"website": "URL"}})
    assert bad.status_code == 422 and bad.json()["detail"]["field"] == "column_mapping"
    assert (
        client.post(f"{API}/{job['id']}/confirm", json={"column_mapping": {"company_name": "Nope"}}).status_code == 422
    )
    assert client.get(f"{API}/{job['id']}").json()["status"] == "awaiting_confirmation"

    assert (
        client.post(f"{API}/{job['id']}/confirm", json={"column_mapping": {"company_name": "Name"}}).status_code == 202
    )
    again = client.post(f"{API}/{job['id']}/confirm", json={"column_mapping": {"company_name": "Name"}})
    assert again.status_code == 409
    assert run_inline == [job["id"]]  # queued exactly once
    assert (
        client.post(f"{API}/{uuid.uuid4()}/confirm", json={"column_mapping": {"company_name": "Name"}}).status_code
        == 404
    )


def test_rejected_upload_leaves_nothing_behind(client, db_session) -> None:
    resp = upload(client, b"not a spreadsheet", "leads.xlsx")
    assert resp.status_code == 422
    assert resp.json()["detail"] == {"message": "This is not a valid .xlsx file.", "field": "file"}
    assert db_session.scalar(select(func.count()).select_from(UploadedFile)) == 0
    assert client.post(API).status_code == 422  # no file at all


def test_oversized_upload_is_refused_before_reading(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    import app.main as main
    from app.core.config import Settings

    monkeypatch.setattr(main, "get_settings", lambda: Settings(database_url="sqlite://", import_max_file_mb=1))
    with TestClient(main.create_app()) as small_client:
        resp = small_client.post(API, files={"file": ("big.csv", b"a" * (3 * 1024 * 1024), "text/csv")})
    assert resp.status_code == 413 and resp.json()["detail"]["field"] == "file"


def test_queue_unavailable_marks_import_failed(client, monkeypatch) -> None:
    def broken(_id):
        raise ConnectionError("redis down")

    monkeypatch.setattr(import_routes.run_import, "delay", broken)
    job = upload(client, csv_bytes("Company\nA\n"), "a.csv", "text/csv").json()
    resp = client.post(f"{API}/{job['id']}/confirm", json={"column_mapping": {"company_name": "Company"}})
    assert resp.status_code == 503
    assert client.get(f"{API}/{job['id']}").json()["status"] == "failed"


def test_missing_file_at_run_time_fails_cleanly(client, db_session, monkeypatch) -> None:
    monkeypatch.setattr(import_routes.run_import, "delay", lambda _id: SimpleNamespace(id="t"))
    job = upload(client, csv_bytes("Company\nA\n"), "a.csv", "text/csv").json()
    client.post(f"{API}/{job['id']}/confirm", json={"column_mapping": {"company_name": "Company"}})
    service = ImportService(db_session)
    record = service.get(uuid.UUID(job["id"]))
    service.file_path(record).unlink()
    service.run(record.id)
    body = client.get(f"{API}/{job['id']}").json()
    assert body["status"] == "failed" and body["error_message"] == "The import stopped unexpectedly."
    assert body["finished_at"]
    # Running again does nothing: only queued imports run.
    service.run(record.id)
    assert db_session.get(ImportJob, record.id).status == "failed"


def test_unknown_import_is_404(client) -> None:
    missing = uuid.uuid4()
    assert client.get(f"{API}/{missing}").status_code == 404
    assert client.get(f"{API}/{missing}/errors").status_code == 404
    assert client.get(f"{API}/{missing}/errors", params={"format": "csv"}).status_code == 404
