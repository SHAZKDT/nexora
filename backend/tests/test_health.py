from pathlib import Path

import pytest

from app.core import storage
from app.core.config import Settings
from app.schemas.system import ComponentStatus
from app.services import health_service


def use_storage_root(monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    monkeypatch.setattr(storage, "get_settings", lambda: Settings(database_url="sqlite://", storage_root=root))


def test_storage_check_creates_and_writes_dirs(monkeypatch, tmp_path: Path) -> None:
    use_storage_root(monkeypatch, tmp_path)
    assert health_service.check_storage().status == "ok"
    assert (tmp_path / "uploads").is_dir() and (tmp_path / "research").is_dir()
    assert list((tmp_path / "uploads").iterdir()) == []  # probe file is cleaned up


def test_storage_check_reports_unusable_dir(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / "uploads").write_text("a file where a folder should be")
    use_storage_root(monkeypatch, tmp_path)
    result = health_service.check_storage()
    assert result.status == "down" and "uploads" in (result.detail or "")


def test_ready_returns_503_when_a_dependency_is_down(client, monkeypatch) -> None:
    monkeypatch.setattr(health_service, "check_database", lambda: ComponentStatus(status="ok"))
    monkeypatch.setattr(health_service, "check_storage", lambda: ComponentStatus(status="ok"))
    monkeypatch.setattr(health_service, "check_redis", lambda: ComponentStatus(status="down"))
    resp = client.get("/health/ready")
    assert resp.status_code == 503
    assert resp.json() == {"status": "down", "database": "ok", "redis": "down", "storage": "ok"}


def test_production_refuses_example_password() -> None:
    with pytest.raises(ValueError, match="change_me"):
        Settings(environment="production", database_url="postgresql+psycopg://sales_user:change_me@postgres/x")
    Settings(environment="development", database_url="postgresql+psycopg://sales_user:change_me@postgres/x")
