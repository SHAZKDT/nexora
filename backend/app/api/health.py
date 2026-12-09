from fastapi import APIRouter, Response, status

from app.services import health_service

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
def live() -> dict:
    """Process is up. Used by the container health check."""
    return {"status": "ok"}


@router.get("/ready")
def ready(response: Response) -> dict:
    """Core dependencies (database, Redis, file storage) are reachable."""
    checks = {
        "database": health_service.check_database(),
        "redis": health_service.check_redis(),
        "storage": health_service.check_storage(),
    }
    ok = all(c.status == "ok" for c in checks.values())
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ok" if ok else "down", **{name: c.status for name, c in checks.items()}}
