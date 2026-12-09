from sqlalchemy import select

from app.models.audit import AuditLog


def test_create_and_get_company(client, db_session) -> None:
    resp = client.post(
        "/api/v1/companies", json={"name": "Acme Inc.", "website": "www.acme.com/", "country": "Germany"}
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["primary_domain"] == "acme.com"
    assert body["websites"][0]["url"] == "https://www.acme.com"
    assert body["websites"][0]["source"] == "manual"
    assert body["websites"][0]["verified"] is False

    fetched = client.get(f"/api/v1/companies/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Acme Inc."

    audit = db_session.scalars(select(AuditLog)).all()
    assert [(a.action, a.entity_id, a.actor) for a in audit] == [("company.created", body["id"], "anonymous")]


def test_duplicate_domain_rejected(client) -> None:
    first = client.post("/api/v1/companies", json={"name": "Acme", "website": "acme.com"})
    assert first.status_code == 201
    dup = client.post("/api/v1/companies", json={"name": "Totally Different", "website": "https://www.acme.com/contact"})
    assert dup.status_code == 409
    assert dup.json()["detail"]["existing_company_id"] == first.json()["id"]


def test_duplicate_name_same_country_rejected(client) -> None:
    assert client.post("/api/v1/companies", json={"name": "Blue Sky Ltd", "country": "UK"}).status_code == 201
    assert client.post("/api/v1/companies", json={"name": "Blue Sky Limited", "country": "uk"}).status_code == 409
    # Same name in another country is a different company.
    assert client.post("/api/v1/companies", json={"name": "Blue Sky", "country": "Ireland"}).status_code == 201


def test_invalid_website_rejected(client) -> None:
    resp = client.post("/api/v1/companies", json={"name": "Evil", "website": "http://169.254.169.254"})
    assert resp.status_code == 422
    assert resp.json()["detail"]["field"] == "website"


def test_blank_name_rejected(client) -> None:
    assert client.post("/api/v1/companies", json={"name": "   "}).status_code == 422


def test_list_and_search(client) -> None:
    for name, site in [("Alpha Systems", "alpha.io"), ("Beta Logistics", "beta.com"), ("Gamma Alpha", None)]:
        payload = {"name": name} | ({"website": site} if site else {})
        assert client.post("/api/v1/companies", json=payload).status_code == 201

    page = client.get("/api/v1/companies", params={"limit": 2}).json()
    assert page["total"] == 3 and len(page["items"]) == 2

    found = client.get("/api/v1/companies", params={"search": "alpha"}).json()
    assert {c["name"] for c in found["items"]} == {"Alpha Systems", "Gamma Alpha"}


def test_unknown_company_404(client) -> None:
    assert client.get("/api/v1/companies/00000000-0000-0000-0000-000000000000").status_code == 404


def test_liveness_and_request_id(client) -> None:
    resp = client.get("/health/live", headers={"x-request-id": "abc-123"})
    assert resp.status_code == 200
    assert resp.headers["x-request-id"] == "abc-123"
