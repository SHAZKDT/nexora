"""Phase 8: sign-in, sessions, roles, user administration, dashboard, company list status, bulk
actions and settings."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.permissions import PUBLIC_ROUTES, ROUTE_PERMISSIONS, Permission, permissions_for
from app.core.security import hash_password, password_problem, verify_password
from app.db.base import utcnow
from app.main import create_app
from app.models import (
    AuditLog,
    Company,
    CompanyResearch,
    CrawlJob,
    ICPConfiguration,
    LeadQualification,
    Opportunity,
    ResearchJob,
    SourceDocument,
    User,
    UserSession,
)
from app.models.enums import UserRole
from app.services.auth_service import AuthService
from tests.conftest import signed_in_as

PASSWORD = "correct-horse-battery-9"


def make_user(db, role: str = "sales", email: str | None = None, must_change: bool = False) -> User:
    return AuthService(db).create_user(
        email=email or f"{role}-{uuid.uuid4().hex[:6]}@nexora.test",
        full_name=f"{role.title()} Person",
        role=UserRole(role),
        password=PASSWORD,
        actor="test",
        must_change=must_change,
    )


def login(client, user: User, password: str = PASSWORD):
    return client.post("/api/auth/login", json={"email": user.email, "password": password})


# ---- passwords --------------------------------------------------------------------------------


def test_password_hashing() -> None:
    stored = hash_password(PASSWORD)
    assert stored.startswith("scrypt$") and PASSWORD not in stored
    assert verify_password(PASSWORD, stored) and not verify_password("wrong-password-123", stored)
    assert hash_password(PASSWORD) != stored  # random salt
    assert not verify_password(PASSWORD, None) and not verify_password(PASSWORD, "garbage")


@pytest.mark.parametrize(
    ("password", "problem"),
    [("short", True), ("aaaaaaaaaaaaaaa", True), ("jane-likes-tea-2026", True), (PASSWORD, False)],
)
def test_password_rules(password: str, problem: bool) -> None:
    assert (password_problem(password, email="jane@example.com") is not None) is problem


# ---- sign-in and sessions ---------------------------------------------------------------------


def test_api_requires_sign_in(anonymous_client) -> None:
    for path in ("/api/companies", "/api/dashboard/summary", "/api/auth/me", "/api/system/status"):
        response = anonymous_client.get(path)
        assert response.status_code == 401 and response.json()["detail"]["reason"] == "not_signed_in", path
    assert anonymous_client.get("/health/live").status_code == 200


def test_sign_in_sets_an_httponly_cookie_and_sign_out_ends_it(anonymous_client, db_session) -> None:
    user = make_user(db_session, "sales")
    response = login(anonymous_client, user)
    assert response.status_code == 200 and response.json()["email"] == user.email
    cookie = response.headers["set-cookie"]
    assert "nexora_session=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    me = anonymous_client.get("/api/auth/me").json()
    assert me["role"] == "sales" and "research" in me["permissions"] and "manage_icp" not in me["permissions"]
    stored = db_session.scalars(select(UserSession)).one()
    assert stored.token_hash not in cookie  # only the hash is stored
    assert anonymous_client.post("/api/auth/logout").status_code == 204
    assert anonymous_client.get("/api/auth/me").status_code == 401
    assert db_session.scalars(select(UserSession)).all() == []


def test_wrong_password_and_unknown_email_look_the_same(anonymous_client, db_session) -> None:
    user = make_user(db_session)
    wrong = login(anonymous_client, user, "not-the-password-1").json()
    unknown = anonymous_client.post(
        "/api/auth/login", json={"email": "nobody@nexora.test", "password": "x" * 12}
    ).json()
    assert wrong["detail"]["message"] == unknown["detail"]["message"] == "Email or password is incorrect."
    actions = db_session.scalars(select(AuditLog.action)).all()
    assert actions.count("auth.login_failed") == 2


def test_repeated_failures_lock_the_account(anonymous_client, db_session) -> None:
    user = make_user(db_session)
    for _ in range(5):
        login(anonymous_client, user, "not-the-password-1")
    locked = login(anonymous_client, user)  # even the right password
    assert locked.status_code == 401 and locked.json()["detail"]["reason"] == "locked"
    db_session.refresh(user)
    user.locked_until = utcnow() - timedelta(seconds=1)
    db_session.commit()
    assert login(anonymous_client, user).status_code == 200


def test_inactive_users_and_expired_sessions_are_refused(anonymous_client, db_session) -> None:
    user = make_user(db_session)
    assert login(anonymous_client, user).status_code == 200
    session_row = db_session.scalars(select(UserSession)).one()
    session_row.last_seen_at = utcnow() - timedelta(days=2)  # idle too long
    db_session.commit()
    assert anonymous_client.get("/api/auth/me").status_code == 401
    user.is_active = False
    db_session.commit()
    assert login(anonymous_client, user).status_code == 401


def test_temporary_password_must_be_changed_first(anonymous_client, db_session) -> None:
    user = make_user(db_session, must_change=True)
    assert login(anonymous_client, user).json()["must_change_password"] is True
    assert anonymous_client.get("/api/companies").status_code == 200  # reading is allowed
    blocked = anonymous_client.post("/api/companies", json={"company_name": "X"})
    assert blocked.status_code == 403 and blocked.json()["detail"]["reason"] == "password_change_required"
    bad = anonymous_client.post(
        "/api/auth/password", json={"current_password": "wrong-password-1", "new_password": "another-good-pass-7"}
    )
    assert bad.status_code == 422
    ok = anonymous_client.post(
        "/api/auth/password", json={"current_password": PASSWORD, "new_password": "another-good-pass-7"}
    )
    assert ok.status_code == 204
    assert anonymous_client.post("/api/companies", json={"company_name": "X"}).status_code == 201


def test_changing_password_signs_out_other_sessions(db_session) -> None:
    from fastapi.testclient import TestClient

    from app.db.session import get_db

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db_session
    user = make_user(db_session)
    with TestClient(app) as first, TestClient(app) as second:
        login(first, user)
        login(second, user)
        first.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "brand-new-pass-77"})
        assert first.get("/api/auth/me").status_code == 200
        assert second.get("/api/auth/me").status_code == 401


# ---- roles ------------------------------------------------------------------------------------


def test_every_write_route_has_a_permission() -> None:
    paths = create_app().openapi()["paths"]
    writes = {(m.upper(), p) for p, ops in paths.items() for m in ops if m != "get" and p.startswith("/api")}
    assert writes - set(ROUTE_PERMISSIONS) - PUBLIC_ROUTES == set()
    assert {k for k in ROUTE_PERMISSIONS if k[1] not in paths or k[0].lower() not in paths[k[1]]} == set()


def test_role_permissions() -> None:
    sales, manager, admin = (permissions_for(r) for r in ("sales", "manager", "admin"))
    assert Permission.RESEARCH in sales and Permission.MANAGE_ICP not in sales
    assert Permission.MANAGE_ICP in manager and Permission.MANAGE_USERS not in manager
    assert set(Permission) == admin


def test_roles_are_enforced_by_the_api(anonymous_client, db_session) -> None:
    sales, manager = make_user(db_session, "sales"), make_user(db_session, "manager")
    login(anonymous_client, sales)
    assert anonymous_client.post("/api/companies", json={"company_name": "Sales Co"}).status_code == 201
    denied = anonymous_client.post("/api/products", json={"name": "P"})
    assert denied.status_code == 403 and denied.json()["detail"]["reason"] == "forbidden"
    assert anonymous_client.get("/api/users").status_code == 403
    anonymous_client.post("/api/auth/logout")
    login(anonymous_client, manager)
    assert anonymous_client.post("/api/products", json={"name": "P"}).status_code == 201
    assert anonymous_client.get("/api/users").status_code == 403


# ---- user administration ----------------------------------------------------------------------


def test_user_administration(client, db_session) -> None:
    created = client.post(
        "/api/users",
        json={
            "email": "New.Person@Nexora.test",
            "full_name": "New Person",
            "role": "sales",
            "password": "temp-pass-4567",
        },
    )
    body = created.json()
    assert created.status_code == 201 and body["email"] == "new.person@nexora.test" and body["must_change_password"]
    assert "password" not in body and "password_hash" not in body
    assert (
        client.post(
            "/api/users", json={**{"email": "new.person@nexora.test"}, "full_name": "x", "password": "temp-pass-4567"}
        ).status_code
        == 409
    )
    assert (
        client.post("/api/users", json={"email": "bad", "full_name": "x", "password": "temp-pass-4567"}).status_code
        == 422
    )
    assert (
        client.post("/api/users", json={"email": "w@nexora.test", "full_name": "x", "password": "short"}).status_code
        == 422
    )

    uid = body["id"]
    assert client.patch(f"/api/users/{uid}", json={"role": "manager"}).json()["role"] == "manager"
    assert client.post(f"/api/users/{uid}/password", json={"password": "another-temp-99"}).json()[
        "must_change_password"
    ]
    assert client.patch(f"/api/users/{uid}", json={"is_active": False}).json()["is_active"] is False
    assert [u["email"] for u in client.get("/api/users").json()] == ["new.person@nexora.test"]


def test_the_last_administrator_cannot_be_removed(db_session) -> None:
    admin = make_user(db_session, "admin")
    other = make_user(db_session, "sales")
    service = AuthService(db_session)
    actor = signed_in_as("admin")()
    with pytest.raises(Exception) as exc:
        service.update_user(admin.id, {"role": UserRole.SALES}, actor=actor)
    assert exc.value.extra["reason"] == "last_admin"
    service.update_user(other.id, {"role": UserRole.ADMIN}, actor=actor)
    service.update_user(admin.id, {"role": UserRole.SALES}, actor=actor)  # another admin remains


def test_cli_creates_the_first_administrator(db_session, engine, monkeypatch, capsys) -> None:
    from sqlalchemy.orm import sessionmaker

    from app import cli

    monkeypatch.setattr(cli, "get_sessionmaker", lambda: sessionmaker(bind=engine, expire_on_commit=False))
    monkeypatch.setenv("NEXORA_NEW_PASSWORD", PASSWORD)
    assert cli.main(["create-user", "--email", "Boss@Nexora.test", "--name", "Boss", "--role", "admin"]) == 0
    assert "Created admin boss@nexora.test" in capsys.readouterr().out
    user = db_session.scalars(select(User).where(User.email == "boss@nexora.test")).one()
    assert user.role == "admin" and not user.must_change_password and verify_password(PASSWORD, user.password_hash)
    with pytest.raises(SystemExit):
        cli.main(["create-user", "--email", "boss@nexora.test", "--name", "Boss"])


# ---- dashboard and company list ---------------------------------------------------------------


@pytest.fixture
def portfolio(db_session):
    """Five companies in different states."""
    names = ["Researched", "Crawled", "Failed", "Running", "Fresh"]
    companies = {
        n: Company(
            company_name=n,
            normalized_name=n.lower(),
            industry="Logistics" if n != "Fresh" else "Retail",
            country="Germany",
            city="Hamburg" if n != "Fresh" else "Berlin",
        )
        for n in names
    }
    db_session.add_all(companies.values())
    db_session.flush()
    db_session.add(CompanyResearch(company_id=companies["Researched"].id, research_summary="x"))
    db_session.add(
        SourceDocument(
            company_id=companies["Crawled"].id,
            source_url="https://c.example",
            source_type="website_page",
            crawl_status="fetched",
            extracted_text="t",
        )
    )
    db_session.add(
        CrawlJob(company_id=companies["Failed"].id, start_url="https://f.example", status="failed", error_message="DNS")
    )
    db_session.add(CrawlJob(company_id=companies["Running"].id, start_url="https://r.example", status="running"))
    icp = ICPConfiguration(name="Default", version=1, is_active=True, criteria={})
    db_session.add(icp)
    db_session.flush()
    for name, status, score in (("Researched", "strong_fit", 88.0), ("Crawled", "potential_fit", 60.0)):
        db_session.add(
            LeadQualification(
                company_id=companies[name].id,
                icp_configuration_id=icp.id,
                qualification_status=status,
                icp_score=score,
                is_current=True,
            )
        )
    db_session.add(
        Opportunity(company_id=companies["Researched"].id, opportunity_title="Idea", review_status="pending_review")
    )
    db_session.commit()
    return companies


def test_dashboard_counts_only_real_data(client, portfolio) -> None:
    summary = client.get("/api/dashboard/summary").json()
    assert summary["companies"] == {"total": 5, "researched": 1, "awaiting_research": 2, "in_progress": 1, "failed": 1}
    assert summary["qualification"]["strong_fit"] == 1 and summary["qualification"]["potential_fit"] == 1
    assert summary["opportunities"]["to_review"] == 1 and summary["opportunities"]["total"] == 1
    assert summary["queue"]["crawl"] == {"pending": 0, "running": 1}
    assert summary["failed_jobs"]["count"] == 1 and summary["failed_jobs"]["items"][0]["company_name"] == "Failed"
    assert all(not a["action"].startswith("auth.") for a in summary["recent_activity"])


def test_each_company_and_step_is_listed_once(client, db_session, portfolio) -> None:
    db_session.add(CrawlJob(company_id=portfolio["Failed"].id, start_url="https://f.example", status="failed"))
    db_session.commit()
    assert len(client.get("/api/dashboard/failed-jobs").json()["items"]) == 1


def test_a_later_success_resolves_a_failure(client, db_session, portfolio) -> None:
    db_session.add(CrawlJob(company_id=portfolio["Failed"].id, start_url="https://f.example", status="completed"))
    db_session.commit()
    assert client.get("/api/dashboard/failed-jobs").json()["items"] == []


def test_company_list_status_filters_and_sorting(client, portfolio) -> None:
    rows = {c["company_name"]: c for c in client.get("/api/companies").json()["items"]}
    assert {n: r["research_status"] for n, r in rows.items()} == {
        "Researched": "researched",
        "Crawled": "crawled",
        "Failed": "failed",
        "Running": "in_progress",
        "Fresh": "not_started",
    }
    assert rows["Researched"]["qualification_status"] == "strong_fit" and rows["Researched"]["icp_score"] == 88.0
    assert (
        rows["Researched"]["opportunity_status"] == "to_review" and rows["Researched"]["opportunities_to_review"] == 1
    )

    def names(**params) -> list[str]:
        return [c["company_name"] for c in client.get("/api/companies", params=params).json()["items"]]

    assert names(research_status="failed") == ["Failed"]
    assert names(opportunity_status="to_review") == ["Researched"]
    assert names(qualification_status="potential_fit") == ["Crawled"]
    assert sorted(names(qualification_status="not_scored")) == ["Failed", "Fresh", "Running"]
    assert names(min_icp_score=70) == ["Researched"]
    assert names(sort="-icp_score")[:2] == ["Researched", "Crawled"]
    assert names(city="berlin") == ["Fresh"] and len(names(industry="Logistics")) == 4
    facets = client.get("/api/companies/facets").json()
    assert facets["industries"] == ["Logistics", "Retail"] and facets["cities"] == ["Berlin", "Hamburg"]
    assert facets["research_status_counts"]["failed"] == 1


def test_bulk_actions_report_each_company(client, db_session, portfolio) -> None:
    ids = [str(portfolio["Fresh"].id), str(portfolio["Researched"].id)]
    result = client.post("/api/companies/bulk", json={"action": "research", "company_ids": ids}).json()["results"]
    assert {r["company_name"]: r["outcome"] for r in result} == {"Fresh": "skipped", "Researched": "skipped"}
    assert "No website pages" in result[0]["message"]
    qualify = client.post("/api/companies/bulk", json={"action": "qualify", "company_ids": ids}).json()["results"]
    assert [r["outcome"] for r in qualify] == ["started", "started"]
    assert client.post("/api/companies/bulk", json={"action": "fly", "company_ids": ids}).status_code == 422


def test_bulk_delete_needs_the_delete_permission(client, db_session, portfolio) -> None:
    from app.api.deps import get_optional_user

    client.app.dependency_overrides[get_optional_user] = signed_in_as("sales")
    ids = [str(portfolio["Fresh"].id)]
    assert client.post("/api/companies/bulk", json={"action": "delete", "company_ids": ids}).status_code == 403
    client.app.dependency_overrides[get_optional_user] = signed_in_as("manager")
    result = client.post("/api/companies/bulk", json={"action": "delete", "company_ids": ids}).json()["results"]
    assert result[0]["outcome"] == "started" and client.get(f"/api/companies/{ids[0]}").status_code == 404


def test_research_jobs_of_both_kinds_are_listed_with_kind(client, db_session, portfolio) -> None:
    db_session.add(ResearchJob(company_id=portfolio["Fresh"].id, kind="opportunity_discovery", status="failed"))
    db_session.commit()
    jobs = client.get("/api/research-jobs").json()["items"]
    assert [j["kind"] for j in jobs] == ["opportunity_discovery"]
    failed = client.get("/api/dashboard/failed-jobs").json()["items"]
    assert {f["kind"] for f in failed} == {"crawl", "discovery"}


# ---- settings ---------------------------------------------------------------------------------


def test_organization_profile_and_read_only_settings(client, db_session) -> None:
    assert client.get("/api/settings/organization").json() is None
    saved = client.put(
        "/api/settings/organization",
        json={"company_name": "Nexora Demo GmbH", "description": "We build route planning software.", "website": " "},
    ).json()
    assert saved["company_name"] == "Nexora Demo GmbH" and saved["website"] is None and saved["updated_by"]
    assert client.get("/api/settings/organization").json()["description"] == "We build route planning software."
    ai = client.get("/api/settings/ai").json()
    assert ai["provider"] == "ollama" and ai["model"] and "source" in ai
    crawler = client.get("/api/settings/crawler").json()
    assert crawler["respects_robots_txt"] is True and crawler["max_pages_per_company"] >= 1

    from app.services.opportunity_service import OpportunityDiscoveryService

    assert OpportunityDiscoveryService(db_session)._our_company().startswith("Nexora Demo GmbH We build route")


def test_sales_cannot_change_settings(client, db_session) -> None:
    from app.api.deps import get_optional_user

    client.app.dependency_overrides[get_optional_user] = signed_in_as("sales")
    assert client.put("/api/settings/organization", json={"company_name": "X"}).status_code == 403
    assert client.get("/api/settings/ai").status_code == 200
