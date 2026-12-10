"""Dependency checks for readiness and the system status page."""

import logging
import tempfile

from sqlalchemy import text

from app.ai.provider_factory import get_ai_provider
from app.core.config import get_settings
from app.core.redis import get_redis
from app.core.storage import storage_dirs
from app.db.session import get_engine
from app.schemas.system import ComponentStatus
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def check_database() -> ComponentStatus:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return ComponentStatus(status="ok")
    except Exception as exc:  # noqa: BLE001 - report any failure as "down"
        logger.warning("database check failed", extra={"error": str(exc)})
        return ComponentStatus(status="down", detail="Database unreachable")


def check_redis() -> ComponentStatus:
    try:
        get_redis().ping()
        return ComponentStatus(status="ok")
    except Exception as exc:  # noqa: BLE001
        logger.warning("redis check failed", extra={"error": str(exc)})
        return ComponentStatus(status="down", detail="Redis unreachable")


def check_storage() -> ComponentStatus:
    """Uploads and research folders exist and are writable."""
    problems = []
    for name, path in storage_dirs().items():
        try:
            path.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path, prefix=".healthcheck-"):
                pass
        except OSError as exc:
            logger.warning("storage check failed", extra={"dir": str(path), "error": str(exc)})
            problems.append(name)
    if problems:
        return ComponentStatus(status="down", detail=f"Not writable: {', '.join(problems)}")
    return ComponentStatus(status="ok", detail="uploads and research writable")


def check_workers() -> ComponentStatus:
    try:
        replies = celery_app.control.ping(timeout=1.0) or []
    except Exception as exc:  # noqa: BLE001
        logger.warning("worker check failed", extra={"error": str(exc)})
        return ComponentStatus(status="down", detail="Could not reach workers")
    if not replies:
        return ComponentStatus(status="down", detail="No Celery workers responded")
    return ComponentStatus(status="ok", detail=f"{len(replies)} worker(s) online")


def check_ai() -> ComponentStatus:
    settings = get_settings()
    provider = get_ai_provider()
    health = provider.health()
    where = settings.ollama_location
    if not health.reachable:
        hint = "is the ollama service running?" if settings.use_docker_ollama else "is the Ollama app running?"
        return ComponentStatus(status="down", detail=f"Ollama on {where} unreachable: {hint}")
    if not health.model_available:
        how = (
            "it is pulled automatically on `docker compose up`"
            if settings.use_docker_ollama
            else f"run `ollama pull {health.model}` on this computer"
        )
        return ComponentStatus(status="degraded", detail=f"Model {health.model!r} not found on {where}; {how}")
    return ComponentStatus(status="ok", detail=f"{health.model} on {where}")
