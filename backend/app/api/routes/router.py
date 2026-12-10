from fastapi import APIRouter

from app.api.routes import companies, crawl, imports, opportunities, qualification, research, system

api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(companies.router)
api_router.include_router(imports.router)
api_router.include_router(crawl.router)
api_router.include_router(research.router)
api_router.include_router(opportunities.router)
api_router.include_router(qualification.router)
