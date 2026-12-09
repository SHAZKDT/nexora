import uuid

from app.db.session import get_sessionmaker
from app.services.imports.service import ImportService
from app.workers.celery_app import celery_app


@celery_app.task(name="imports.run")
def run_import(import_id: str) -> None:
    """Import every row of a confirmed upload. Safe to deliver twice: only a queued import runs."""
    with get_sessionmaker()() as session:
        ImportService(session).run(uuid.UUID(import_id))
