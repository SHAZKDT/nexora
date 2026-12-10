"""Test setup.

Tests run against TEST_DATABASE_URL (PostgreSQL inside Docker, see README) or, when unset,
an in-memory SQLite database so pure-Python tests can run anywhere.
"""

import os
import tempfile

# Uploaded test files go to a throwaway folder, never the real uploads volume.
os.environ["STORAGE_ROOT"] = tempfile.mkdtemp(prefix="nexora-test-storage-")

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("LOG_JSON", "false")

from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, event  # noqa: E402
from sqlalchemy.orm import Session, sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: E402, F401
from app.db.base import Base  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture(scope="session")
def engine():
    if TEST_DATABASE_URL.startswith("sqlite"):
        eng = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False}, poolclass=StaticPool)

        @event.listens_for(eng, "connect")
        def _sqlite_foreign_keys(dbapi_connection, _record):  # SQLite ignores FKs unless asked
            dbapi_connection.execute("PRAGMA foreign_keys=ON")
    else:
        eng = create_engine(TEST_DATABASE_URL)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture
def db_session(engine) -> Iterator[Session]:
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        # Clean tables between tests (children first).
        with engine.begin() as conn:
            for table in reversed(Base.metadata.sorted_tables):
                conn.execute(table.delete())


def signed_in_as(role: str = "admin", email: str = "tester@nexora.test"):
    """A dependency override standing in for a signed-in user (real sign-in is tested in test_auth)."""
    import uuid

    from app.models.enums import UserRole
    from app.services.auth_service import CurrentUser

    user = CurrentUser(id=uuid.uuid4(), email=email, full_name="Test User", role=UserRole(role))
    return lambda: user


@pytest.fixture
def client(db_session: Session) -> Iterator[TestClient]:
    """API client signed in as an administrator."""
    from app.api.deps import get_optional_user

    application = create_app()
    application.dependency_overrides[get_db] = lambda: db_session
    application.dependency_overrides[get_optional_user] = signed_in_as("admin")
    with TestClient(application) as test_client:
        yield test_client


@pytest.fixture
def anonymous_client(db_session: Session) -> Iterator[TestClient]:
    """API client with no session: only real sign-in works."""
    application = create_app()
    application.dependency_overrides[get_db] = lambda: db_session
    with TestClient(application) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def queued_qualification(monkeypatch):
    """Never send qualification tasks to a real broker from tests; record them instead."""
    from app.api.routes import companies as company_routes
    from app.workers.tasks import qualification as tasks

    calls: list[str] = []
    monkeypatch.setattr(tasks, "queue_company", lambda company_id: calls.append(f"company:{company_id}"))
    monkeypatch.setattr(company_routes, "queue_company", lambda company_id: calls.append(f"company:{company_id}"))
    monkeypatch.setattr(tasks, "queue_recalculation", lambda: calls.append("all"))
    return calls
