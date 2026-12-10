"""Celery tasks for lead qualification (default queue: deterministic and quick, no AI)."""

import logging
import uuid

from app.db.session import get_sessionmaker
from app.services.qualification_service import QualificationService
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="qualification.recalculate_all")
def recalculate_all() -> dict:
    """Score every company against the active ICP (after an ICP or product change, or an import)."""
    with get_sessionmaker()() as session:
        return QualificationService(session).recalculate_all()


@celery_app.task(name="qualification.qualify_company")
def qualify_company(company_id: str) -> None:
    """Score one company (after its research finished or its details changed)."""
    with get_sessionmaker()() as session:
        service = QualificationService(session)
        if service.active_icp() is None:
            return
        try:
            service.qualify_one(uuid.UUID(company_id))
        except Exception:  # noqa: BLE001 - a scoring problem must not break the caller's job
            logger.exception("qualification failed", extra={"company_id": company_id})


def queue_recalculation() -> None:
    """Best effort: a queue outage must not block saving an ICP or product."""
    try:
        recalculate_all.delay()
    except Exception:  # noqa: BLE001
        logger.exception("could not queue qualification recalculation")


def queue_company(company_id: uuid.UUID) -> None:
    try:
        qualify_company.delay(str(company_id))
    except Exception:  # noqa: BLE001
        logger.exception("could not queue qualification", extra={"company_id": str(company_id)})
