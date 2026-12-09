from concurrent.futures import ThreadPoolExecutor

from celery.result import AsyncResult
from fastapi import APIRouter

from app import __version__
from app.core.config import get_settings
from app.schemas.system import ComponentStatus, SystemStatus, TaskState, TaskSubmitted
from app.services import health_service
from app.workers.celery_app import celery_app
from app.workers.tasks.system import ping

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/status", response_model=SystemStatus)
def system_status() -> SystemStatus:
    checks = {
        "database": health_service.check_database,
        "redis": health_service.check_redis,
        "storage": health_service.check_storage,
        "workers": health_service.check_workers,
        "ai": health_service.check_ai,
    }
    with ThreadPoolExecutor(max_workers=len(checks)) as pool:
        futures = {name: pool.submit(fn) for name, fn in checks.items()}
        components: dict[str, ComponentStatus] = {name: f.result() for name, f in futures.items()}

    core = [components["database"], components["redis"], components["storage"]]
    if any(c.status == "down" for c in core):
        overall = "down"
    elif all(c.status == "ok" for c in components.values()):
        overall = "ok"
    else:
        overall = "degraded"
    settings = get_settings()
    return SystemStatus(status=overall, version=__version__, environment=settings.environment, components=components)


@router.post("/worker-ping", response_model=TaskSubmitted, status_code=202)
def submit_worker_ping() -> TaskSubmitted:
    """Queue a no-op task to verify the full background-job path."""
    result = ping.delay()
    return TaskSubmitted(task_id=result.id)


@router.get("/tasks/{task_id}", response_model=TaskState)
def get_task_state(task_id: str) -> TaskState:
    result = AsyncResult(task_id, app=celery_app)
    payload = result.result if result.successful() and isinstance(result.result, dict) else None
    return TaskState(task_id=task_id, state=result.state, result=payload)
