"""Crawl APIs, the Celery task wrapper, website discovery status and the search connector."""

import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.api.routes import crawl as crawl_routes
from app.connectors.search import SearchProvider, SearchResult
from app.db.base import utcnow
from app.models import Company, CompanyWebsite, CrawlJob, SourceDocument
from app.services.website_discovery import DiscoveryNotConfigured, WebsiteDiscoveryService
from app.workers.tasks import crawl as crawl_task

COMPANIES = "/api/companies"


@pytest.fixture
def queued(monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(
        crawl_routes.run_crawl, "delay", lambda job_id: calls.append(job_id) or SimpleNamespace(id="t-1")
    )
    return calls


def company(client, **fields) -> dict:
    resp = client.post(COMPANIES, json={"company_name": "Acme", **fields})
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---- discovery status ------------------------------------------------------------------------


def test_website_discovery_status_follows_the_website(client) -> None:
    no_site = company(client, company_name="No Site Ltd")
    assert no_site["website_discovery_status"] == "required"
    with_site = company(client, company_name="Has Site", website="hassite.com")
    assert with_site["website_discovery_status"] == "not_required"
    cleared = client.patch(f"{COMPANIES}/{with_site['id']}", json={"website": None}).json()
    assert cleared["website_discovery_status"] == "required"
    added = client.patch(f"{COMPANIES}/{no_site['id']}", json={"website": "nosite.com"}).json()
    assert added["website_discovery_status"] == "not_required"


def test_crawl_needs_a_website(client, queued) -> None:
    no_site = company(client)
    resp = client.post(f"{COMPANIES}/{no_site['id']}/crawl")
    assert resp.status_code == 409 and resp.json()["detail"]["reason"] == "website_discovery_required"
    assert queued == []


# ---- jobs ------------------------------------------------------------------------------------


def test_start_list_get_and_cancel(client, db_session, queued) -> None:
    acme = company(client, website="acme.com")
    client.post(f"{COMPANIES}/{acme['id']}/websites", json={"website_url": "acme.de", "website_type": "regional"})
    rejected = client.post(f"{COMPANIES}/{acme['id']}/websites", json={"website_url": "acme-spam.net"}).json()
    client.patch(f"{COMPANIES}/{acme['id']}/websites/{rejected['id']}", json={"verification_status": "rejected"})

    resp = client.post(f"{COMPANIES}/{acme['id']}/crawl")
    assert resp.status_code == 202, resp.text
    job = resp.json()
    assert job["status"] == "pending" and job["company"]["company_name"] == "Acme"
    assert job["start_url"] == "https://acme.com"
    assert job["scope_domains"] == ["acme.com", "acme.de"]  # the rejected domain is out of scope
    assert queued == [job["id"]]

    again = client.post(f"{COMPANIES}/{acme['id']}/crawl")
    assert again.status_code == 409 and again.json()["detail"]["crawl_job_id"] == job["id"]

    detail = client.get(f"/api/crawl-jobs/{job['id']}").json()
    assert detail["pages"] == [] and detail["pages_processed"] == 0 and detail["progress_percent"] == 0
    listed = client.get("/api/crawl-jobs", params={"company_id": acme["id"], "status": "pending"}).json()
    assert [j["id"] for j in listed["items"]] == [job["id"]]

    cancelled = client.post(f"/api/crawl-jobs/{job['id']}/cancel").json()
    assert cancelled["status"] == "cancelled" and cancelled["finished_at"]
    assert client.post(f"/api/crawl-jobs/{job['id']}/cancel").status_code == 409
    # A new crawl can start once the previous one has ended (this is also how a crawl is retried).
    assert client.post(f"{COMPANIES}/{acme['id']}/crawl").status_code == 202


def test_cancelling_a_running_crawl_requests_a_stop(client, db_session, queued) -> None:
    acme = company(client, website="acme.com")
    job_id = client.post(f"{COMPANIES}/{acme['id']}/crawl").json()["id"]
    record = db_session.get(CrawlJob, uuid.UUID(job_id))
    record.status = "running"
    db_session.commit()
    body = client.post(f"/api/crawl-jobs/{job_id}/cancel").json()
    assert body["status"] == "running" and body["cancel_requested_at"]


def test_queue_outage_marks_the_crawl_failed(client, monkeypatch) -> None:
    def broken(_job_id):
        raise ConnectionError("redis down")

    monkeypatch.setattr(crawl_routes.run_crawl, "delay", broken)
    acme = company(client, website="acme.com")
    assert client.post(f"{COMPANIES}/{acme['id']}/crawl").status_code == 503
    assert client.get("/api/crawl-jobs").json()["items"][0]["status"] == "failed"


def test_unknown_ids_are_404(client) -> None:
    missing = uuid.uuid4()
    assert client.post(f"{COMPANIES}/{missing}/crawl").status_code == 404
    assert client.get(f"/api/crawl-jobs/{missing}").status_code == 404
    assert client.post(f"/api/crawl-jobs/{missing}/cancel").status_code == 404
    assert client.get(f"{COMPANIES}/{missing}/sources").status_code == 404


# ---- worker task -----------------------------------------------------------------------------


def test_one_failing_crawl_does_not_affect_another(db_session, engine, monkeypatch) -> None:
    monkeypatch.setattr(crawl_task, "get_sessionmaker", lambda: sessionmaker(bind=engine, expire_on_commit=False))

    async def fake_crawl(session, job):  # noqa: ANN001
        if job.start_url.endswith("broken.com"):
            raise RuntimeError("browser crashed")
        job.pages_fetched = 3
        job.status = "completed"
        job.finished_at = utcnow()
        session.commit()

    monkeypatch.setattr(crawl_task, "_crawl", fake_crawl)
    jobs = []
    for name in ("broken.com", "fine.com"):
        c = Company(company_name=name, normalized_name=name, website=f"https://{name}", primary_domain=name)
        db_session.add(c)
        db_session.flush()
        job = CrawlJob(company_id=c.id, start_url=f"https://{name}", scope_domains=[name])
        db_session.add(job)
        jobs.append(job)
    db_session.commit()

    for job in jobs:
        crawl_task.run_crawl(str(job.id))
    db_session.expire_all()
    broken, fine = (db_session.get(CrawlJob, j.id) for j in jobs)
    assert broken.status == "failed" and broken.error_message == "The crawl stopped unexpectedly"
    assert fine.status == "completed" and fine.pages_fetched == 3

    crawl_task.run_crawl(str(fine.id))  # delivered twice: a finished job is not re-run
    db_session.expire_all()
    assert db_session.get(CrawlJob, fine.id).status == "completed"


# ---- sources ---------------------------------------------------------------------------------


def test_sources_list_and_viewer(client, db_session) -> None:
    acme = company(client, website="acme.com")
    other = company(client, company_name="Other", website="other.com")
    doc = SourceDocument(
        company_id=uuid.UUID(acme["id"]),
        source_url="https://acme.com/about",
        source_type="website_page",
        page_title="About Acme",
        extracted_text="Acme   builds\n\npumps. " + "More text. " * 100,
        content_hash="a" * 64,
        http_status=200,
        fetched_at=utcnow(),
        crawl_status="fetched",
        evidence_metadata={"category": "about"},
    )
    db_session.add(doc)
    db_session.commit()

    page = client.get(f"{COMPANIES}/{acme['id']}/sources").json()
    assert page["total"] == 1
    item = page["items"][0]
    assert item["page_title"] == "About Acme" and item["excerpt"].startswith("Acme builds pumps.")
    assert len(item["excerpt"]) <= 300 and "extracted_text" not in item

    full = client.get(f"{COMPANIES}/{acme['id']}/sources/{doc.id}").json()
    assert full["extracted_text"].startswith("Acme   builds") and full["evidence_metadata"] == {"category": "about"}
    assert client.get(f"{COMPANIES}/{other['id']}/sources/{doc.id}").status_code == 404


# ---- website discovery -----------------------------------------------------------------------


class FakeSearch(SearchProvider):
    name = "fake"

    def __init__(self, results: list[str]) -> None:
        self.results = results
        self.queries: list[str] = []

    def search(self, query: str, *, limit: int = 5) -> list[SearchResult]:
        self.queries.append(query)
        return [SearchResult(url=u) for u in self.results]


def test_discovery_without_a_provider_does_nothing(client, db_session) -> None:
    acme = company(client, city="Hamburg", country="Germany")
    with pytest.raises(DiscoveryNotConfigured, match="No approved search provider"):
        WebsiteDiscoveryService(db_session, None).discover(uuid.UUID(acme["id"]), actor="test")
    assert db_session.scalars(select(CompanyWebsite)).all() == []


def test_discovery_results_are_unverified_candidates_only(client, db_session) -> None:
    acme = company(client, city="Hamburg", country="Germany")
    search = FakeSearch(
        ["https://www.linkedin.com/company/acme", "acme-hamburg.de", "https://acme-hamburg.de/about", "not a url"]
    )
    outcome = WebsiteDiscoveryService(db_session, search).discover(uuid.UUID(acme["id"]), actor="test")
    assert search.queries == ['"Acme" Hamburg Germany official website']
    assert [c.domain for c in outcome.candidates] == ["acme-hamburg.de"]  # LinkedIn skipped, duplicate merged
    candidate = outcome.candidates[0]
    assert (candidate.source, candidate.verification_status, candidate.website_type) == (
        "discovered",
        "unverified",
        "other",
    )
    body = client.get(f"{COMPANIES}/{acme['id']}").json()
    assert body["website"] is None and body["website_discovery_status"] == "required"  # nothing is assumed


def test_discovery_skips_companies_with_a_website(client, db_session) -> None:
    acme = company(client, website="acme.com")
    outcome = WebsiteDiscoveryService(db_session, FakeSearch(["x.com"])).discover(uuid.UUID(acme["id"]), actor="t")
    assert outcome.candidates == [] and "already has a website" in outcome.message
