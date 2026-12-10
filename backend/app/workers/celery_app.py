from celery import Celery
from celery.signals import setup_logging

from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()

celery_app = Celery(
    "nexora",
    broker=settings.broker_url,
    backend=settings.result_backend,
    include=["app.workers.tasks.system", "app.workers.tasks.imports", "app.workers.tasks.crawl"],
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,  # long-running crawl/AI tasks: don't hoard work
    result_expires=60 * 60 * 24,
    broker_connection_retry_on_startup=True,
    task_track_started=True,
    # Crawls need Chromium and run on their own queue/worker; everything else uses the default queue.
    task_routes={"crawl.*": {"queue": "crawl"}},
)


@setup_logging.connect
def _configure_celery_logging(**_: object) -> None:
    configure_logging(settings.log_level, settings.log_json)
