from fastapi import APIRouter, Depends

from app.api.deps import authorize
from app.api.routes import (
    auth,
    companies,
    crawl,
    dashboard,
    imports,
    opportunities,
    qualification,
    research,
    settings,
    system,
)

# Every API route needs a signed-in user with the right permission (app.core.permissions).
api_router = APIRouter(dependencies=[Depends(authorize)])
api_router.include_router(auth.router)
api_router.include_router(system.router)
api_router.include_router(dashboard.router)
api_router.include_router(companies.router)
api_router.include_router(imports.router)
api_router.include_router(crawl.router)
api_router.include_router(research.router)
api_router.include_router(opportunities.router)
api_router.include_router(qualification.router)
api_router.include_router(settings.router)
