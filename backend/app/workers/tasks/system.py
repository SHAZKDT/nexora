import socket
from datetime import UTC, datetime

from app.workers.celery_app import celery_app


@celery_app.task(name="system.ping")
def ping() -> dict:
    """Round-trip check that the broker, a worker and the result backend all work."""
    return {"pong": True, "worker": socket.gethostname(), "at": datetime.now(UTC).isoformat()}
