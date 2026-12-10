import uuid

from sqlalchemy import select

from app.models import AuditLog, Company, CompanyResearch

API = "/api/companies"


def create(client, **fields):
    resp = client.post(API, json={"company_name": "Acme Inc.", **fields})
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---- create / get ------------------------------------------------------------------------


def test_create_with_all_fields_and_get(client, db_session) -> None:
    body = create(
        client,
        website="www.Acme.com/",
        industry="Logistics",
        country="Germany",
        city="Hamburg",
        company_description="Cold-chain trucking",
        employee_range="51-200",
        revenue_range="$10M-$50M",
        linkedin_url="linkedin.com/company/Acme-Inc/about/",
    )
    assert body["normalized_name"] == "acme"
    assert body["website"] == "https://www.acme.com"
    assert body["primary_domain"] == "acme.com"
    assert body["linkedin_url"] == "https://www.linkedin.com/company/acme-inc"
    assert body["company_status"] == "active"
    assert body["duplicate_status"] == "none" and body["possible_duplicate_of"] is None
    [site] = body["websites"]
    assert (site["website_url"], site["website_type"], site["verification_status"], site["source"]) == (
        "https://www.acme.com",
        "primary",
        "unverified",
        "manual",
    )

    fetched = client.get(f"{API}/{body['id']}").json()
    assert fetched == body

    [entry] = db_session.scalars(select(AuditLog)).all()
    assert (entry.action, entry.entity_id, entry.actor) == ("company.created", body["id"], "tester@nexora.test")


def test_blank_name_and_bad_urls_rejected(client) -> None:
    assert client.post(API, json={"company_name": "   "}).status_code == 422
    bad_site = client.post(API, json={"company_name": "X", "website": "http://169.254.169.254"})
    assert bad_site.status_code == 422 and bad_site.json()["detail"]["field"] == "website"
    bad_li = client.post(API, json={"company_name": "X", "linkedin_url": "https://example.com/company/x"})
    assert bad_li.status_code == 422 and bad_li.json()["detail"]["field"] == "linkedin_url"


def test_unknown_company_is_404(client) -> None:
    missing = uuid.uuid4()
    assert client.get(f"{API}/{missing}").status_code == 404
    assert client.patch(f"{API}/{missing}", json={"city": "x"}).status_code == 404
    assert client.delete(f"{API}/{missing}").status_code == 404
    assert client.get(f"{API}/{missing}/research").status_code == 404


# ---- duplicates --------------------------------------------------------------------------


def test_same_domain_is_a_certain_duplicate(client) -> None:
    first = create(client, company_name="Acme", website="acme.com")
    for variant in ("https://www.acme.com/contact", "HTTP://ACME.COM", "acme.com/"):
        resp = client.post(API, json={"company_name": "Totally Different", "website": variant})
        assert resp.status_code == 409, variant
        detail = resp.json()["detail"]
        assert detail["reason"] == "duplicate_domain"
        assert detail["existing_company_id"] == first["id"]


def test_domain_on_a_secondary_website_also_conflicts(client) -> None:
    first = create(client, company_name="Acme", website="acme.com")
    assert client.post(f"{API}/{first['id']}/websites", json={"website_url": "acme.de"}).status_code == 201
    assert client.post(API, json={"company_name": "Other", "website": "www.acme.de"}).status_code == 409


def test_same_name_is_flagged_not_merged(client) -> None:
    original = create(client, company_name="Blue Sky Ltd", country="UK")
    maybe = create(client, company_name="Blue Sky Limited", country="uk", website="bluesky.co.uk")
    assert maybe["id"] != original["id"]
    assert maybe["duplicate_status"] == "possible_duplicate"
    assert maybe["possible_duplicate_of"]["id"] == original["id"]
    # A different known country is treated as a different company.
    assert create(client, company_name="Blue Sky", country="Ireland")["duplicate_status"] == "none"
    # An unknown country could be any of them: flagged against the oldest match.
    unknown = create(client, company_name="Blue Sky")
    assert unknown["duplicate_status"] == "possible_duplicate"
    assert unknown["possible_duplicate_of"]["id"] == original["id"]
    # Both records exist; nothing was merged.
    assert client.get(API, params={"search": "blue sky"}).json()["total"] == 4


def test_reviewed_distinct_is_kept(client) -> None:
    create(client, company_name="Nova GmbH", country="DE")
    flagged = create(client, company_name="Nova AG", country="DE")
    resp = client.patch(f"{API}/{flagged['id']}", json={"duplicate_status": "reviewed_distinct"})
    assert resp.status_code == 200 and resp.json()["duplicate_status"] == "reviewed_distinct"
    # Editing the name later does not re-flag a decision a person made.
    again = client.patch(f"{API}/{flagged['id']}", json={"company_name": "Nova Holding"}).json()
    assert again["duplicate_status"] == "reviewed_distinct"
    # Only "reviewed_distinct" can be set by hand.
    assert client.patch(f"{API}/{flagged['id']}", json={"duplicate_status": "none"}).status_code == 422


def test_renaming_updates_the_duplicate_flag(client) -> None:
    create(client, company_name="Orbit Systems", country="US")
    other = create(client, company_name="Orbital", country="US")
    assert other["duplicate_status"] == "none"
    renamed = client.patch(f"{API}/{other['id']}", json={"company_name": "Orbit Systems Inc"}).json()
    assert renamed["duplicate_status"] == "possible_duplicate"
    back = client.patch(f"{API}/{other['id']}", json={"company_name": "Orbital"}).json()
    assert back["duplicate_status"] == "none" and back["possible_duplicate_of"] is None


# ---- update ------------------------------------------------------------------------------


def test_patch_changes_only_sent_fields_and_null_clears(client, db_session) -> None:
    company = create(client, website="acme.com", city="Hamburg", industry="Logistics")
    resp = client.patch(f"{API}/{company['id']}", json={"city": "Berlin", "industry": None, "employee_range": "11-50"})
    body = resp.json()
    assert resp.status_code == 200
    assert (body["city"], body["industry"], body["employee_range"]) == ("Berlin", None, "11-50")
    assert body["website"] == "https://acme.com" and body["company_name"] == "Acme Inc."

    entry = db_session.scalars(select(AuditLog).where(AuditLog.action == "company.updated")).one()
    assert entry.details["changes"]["city"] == ["Hamburg", "Berlin"]
    assert entry.details["changes"]["industry"] == ["Logistics", None]


def test_patch_rejects_null_name_and_status(client) -> None:
    company = create(client)
    assert client.patch(f"{API}/{company['id']}", json={"company_name": None}).status_code == 422
    assert client.patch(f"{API}/{company['id']}", json={"company_status": None}).status_code == 422
    assert (
        client.patch(f"{API}/{company['id']}", json={"company_status": "archived"}).json()["company_status"]
        == "archived"
    )


def test_patch_website_replaces_primary_and_keeps_old_as_secondary(client) -> None:
    company = create(client, website="acme.com")
    body = client.patch(f"{API}/{company['id']}", json={"website": "https://acme-group.com/en"}).json()
    assert body["website"] == "https://acme-group.com/en" and body["primary_domain"] == "acme-group.com"
    types = {w["domain"]: w["website_type"] for w in body["websites"]}
    assert types == {"acme.com": "secondary", "acme-group.com": "primary"}

    cleared = client.patch(f"{API}/{company['id']}", json={"website": None}).json()
    assert cleared["website"] is None and cleared["primary_domain"] is None
    assert len(cleared["websites"]) == 2  # sites are kept, just no longer primary


def test_patch_website_to_another_companys_domain_conflicts(client) -> None:
    create(client, company_name="Taken", website="taken.com")
    mine = create(client, company_name="Mine", website="mine.com")
    resp = client.patch(f"{API}/{mine['id']}", json={"website": "www.taken.com"})
    assert resp.status_code == 409
    assert client.get(f"{API}/{mine['id']}").json()["website"] == "https://mine.com"


# ---- delete ------------------------------------------------------------------------------


def test_delete_is_soft_and_frees_the_domain(client, db_session) -> None:
    company = create(client, company_name="Gone Ltd", website="gone.com", country="UK")
    flagged = create(client, company_name="Gone Limited", country="UK")
    assert flagged["duplicate_status"] == "possible_duplicate"

    assert client.delete(f"{API}/{company['id']}").status_code == 204
    assert client.get(f"{API}/{company['id']}").status_code == 404
    assert client.delete(f"{API}/{company['id']}").status_code == 404
    assert company["id"] not in {c["id"] for c in client.get(API).json()["items"]}

    # The row still exists for history.
    row = db_session.get(Company, uuid.UUID(company["id"]))
    db_session.refresh(row)
    assert row is not None and row.deleted_at is not None
    # The company flagged against it is re-checked; the domain can be used again.
    assert client.get(f"{API}/{flagged['id']}").json()["duplicate_status"] == "none"
    assert create(client, company_name="New Owner", website="gone.com")["primary_domain"] == "gone.com"
    actions = db_session.scalars(select(AuditLog.action)).all()
    assert "company.deleted" in actions


# ---- list --------------------------------------------------------------------------------


def seed_list(client) -> dict[str, str]:
    rows = [
        {"company_name": "Alpha Systems", "website": "alpha.io", "country": "Germany", "industry": "Software"},
        {"company_name": "Beta Logistics", "website": "beta.com", "country": "France", "industry": "Logistics"},
        {"company_name": "Gamma Alpha", "country": "germany", "industry": "Logistics"},
        {"company_name": "Delta Foods", "website": "delta.com", "country": "Spain", "city": "Madrid"},
    ]
    return {row["company_name"]: create(client, **row)["id"] for row in rows}


def names(resp) -> list[str]:
    assert resp.status_code == 200, resp.text
    return [c["company_name"] for c in resp.json()["items"]]


def test_list_filters(client) -> None:
    ids = seed_list(client)
    client.patch(f"{API}/{ids['Delta Foods']}", json={"company_status": "archived"})

    assert set(names(client.get(API, params={"search": "alpha"}))) == {"Alpha Systems", "Gamma Alpha"}
    assert set(names(client.get(API, params={"search": "beta.com"}))) == {"Beta Logistics"}
    assert set(names(client.get(API, params={"country": "GERMANY"}))) == {"Alpha Systems", "Gamma Alpha"}
    assert set(names(client.get(API, params={"industry": "logistics"}))) == {"Beta Logistics", "Gamma Alpha"}
    assert set(names(client.get(API, params={"city": "madrid"}))) == {"Delta Foods"}
    assert set(names(client.get(API, params={"company_status": "archived"}))) == {"Delta Foods"}
    assert set(names(client.get(API, params={"has_website": "false"}))) == {"Gamma Alpha"}
    assert names(client.get(API, params={"duplicate_status": "possible_duplicate"})) == []


def test_list_sorting_and_pagination(client) -> None:
    seed_list(client)
    assert names(client.get(API, params={"sort": "company_name"})) == [
        "Alpha Systems",
        "Beta Logistics",
        "Delta Foods",
        "Gamma Alpha",
    ]
    page = client.get(API, params={"sort": "company_name", "limit": 2, "offset": 2}).json()
    assert page["total"] == 4 and [c["company_name"] for c in page["items"]] == ["Delta Foods", "Gamma Alpha"]
    assert client.get(API, params={"sort": "drop table"}).status_code == 422
    assert client.get(API, params={"limit": 500}).status_code == 422


# ---- websites ----------------------------------------------------------------------------


def test_website_management(client) -> None:
    company = create(client, website="acme.com")
    base = f"{API}/{company['id']}/websites"

    regional = client.post(base, json={"website_url": "acme.fr", "website_type": "regional"})
    assert regional.status_code == 201 and regional.json()["website_type"] == "regional"
    assert client.post(base, json={"website_url": "www.acme.fr"}).status_code == 409

    verified = client.patch(f"{base}/{regional.json()['id']}", json={"verification_status": "verified"})
    assert verified.json()["verification_status"] == "verified"

    promoted = client.patch(f"{base}/{regional.json()['id']}", json={"website_type": "primary"})
    assert promoted.json()["website_type"] == "primary"
    body = client.get(f"{API}/{company['id']}").json()
    assert body["primary_domain"] == "acme.fr"
    assert {w["domain"]: w["website_type"] for w in body["websites"]} == {"acme.com": "secondary", "acme.fr": "primary"}

    assert client.delete(f"{base}/{regional.json()['id']}").status_code == 204
    body = client.get(f"{API}/{company['id']}").json()
    assert body["website"] is None and [w["domain"] for w in body["websites"]] == ["acme.com"]
    assert client.delete(f"{base}/{uuid.uuid4()}").status_code == 404


# ---- research ----------------------------------------------------------------------------


def test_research_is_empty_before_research_runs(client) -> None:
    company = create(client)
    body = client.get(f"{API}/{company['id']}/research").json()
    assert body == {"company_id": company["id"], "items": [], "total": 0, "limit": 20, "offset": 0}


def test_research_lists_newest_first_with_findings(client, db_session) -> None:
    from datetime import UTC, datetime, timedelta

    company = create(client)
    cid = uuid.UUID(company["id"])
    doc_id = str(uuid.uuid4())
    now = datetime.now(UTC)
    db_session.add_all(
        [
            CompanyResearch(company_id=cid, research_summary="old", created_at=now - timedelta(days=1)),
            CompanyResearch(
                company_id=cid,
                research_summary="new",
                industries_served=["Cold chain"],
                evidence_references=[
                    {
                        "claim": "Serves cold-chain customers",
                        "source_url": "https://acme.com/about",
                        "source_document_id": doc_id,
                        "supporting_excerpt": "We ship chilled goods",
                        "evidence_type": "direct_fact",
                        "confidence": 0.9,
                        "verification": "verified",
                    }
                ],
                research_confidence="medium",
                model_name="qwen3.5:9b",
                created_at=now,
            ),
        ]
    )
    db_session.commit()

    body = client.get(f"{API}/{company['id']}/research").json()
    assert body["total"] == 2 and [r["company_summary"] for r in body["items"]] == ["new", "old"]
    newest = body["items"][0]
    assert newest["industries_served"] == ["Cold chain"]
    evidence = newest["evidence_references"][0]
    assert evidence["source_document_id"] == doc_id and evidence["verification"] == "verified"
    assert body["items"][1]["research_confidence"] == "unknown"

    client.delete(f"{API}/{company['id']}")
    assert client.get(f"{API}/{company['id']}/research").status_code == 404
