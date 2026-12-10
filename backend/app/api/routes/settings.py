"""Settings: our organization profile (editable) and the effective AI and crawler configuration.

AI and crawler settings come from environment variables (.env) and are shown read-only: they are
deployment configuration, applied to every worker at start-up.
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_actor
from app.core.config import get_settings
from app.db.session import get_db
from app.models.user import OrganizationProfile
from app.repositories.audit_repository import AuditRepository
from app.schemas.auth import OrganizationProfileBody, OrganizationProfileRead

router = APIRouter(prefix="/settings", tags=["settings"])

DbSession = Annotated[Session, Depends(get_db)]
Actor = Annotated[str, Depends(get_actor)]


@router.get("/organization", response_model=OrganizationProfileRead | None)
def get_organization(db: DbSession) -> OrganizationProfileRead | None:
    """Our company profile, or null when not set yet."""
    profile = db.scalars(select(OrganizationProfile)).first()
    return OrganizationProfileRead.model_validate(profile) if profile else None


@router.put("/organization", response_model=OrganizationProfileRead)
def put_organization(body: OrganizationProfileBody, db: DbSession, actor: Actor) -> OrganizationProfileRead:
    """Save our company profile. Its description is given to the model during opportunity discovery."""
    profile = db.scalars(select(OrganizationProfile)).first() or OrganizationProfile()
    for key, value in body.model_dump().items():
        setattr(profile, key, value)
    profile.updated_by = actor
    db.add(profile)
    db.flush()
    AuditRepository(db).record(
        actor=actor, action="settings.organization_saved", entity_type="organization_profile", entity_id=str(profile.id)
    )
    db.commit()
    return OrganizationProfileRead.model_validate(profile)


@router.get("/ai")
def ai_settings() -> dict:
    """Effective local-AI configuration (from .env). Model health is on /api/system/status."""
    s = get_settings()
    return {
        "provider": s.ai_provider,
        "runtime": "Ollama in Docker" if s.use_docker_ollama else "Ollama on this computer (host)",
        "model": s.ollama_model,
        "temperature": s.ai_temperature,
        "timeout_seconds": s.ai_timeout,
        "context_tokens": s.ai_context_tokens,
        "max_output_tokens": s.ai_max_output_tokens,
        "max_input_chars": s.ai_max_input_chars,
        "max_retries": s.ai_max_retries,
        "auto_research_after_crawl": s.ai_auto_research_after_crawl,
        "auto_discover_opportunities": s.ai_auto_discover_opportunities,
        "external_providers_allowed": s.ai_allow_external_providers,
        "source": "Environment variables (.env); restart the workers after changing them.",
    }


@router.get("/crawler")
def crawler_settings() -> dict:
    """Effective crawler configuration (from .env)."""
    s = get_settings()
    return {
        "max_pages_per_company": s.crawl_max_pages,
        "max_depth": s.crawl_max_depth,
        "max_pages_per_category": s.crawl_max_per_category,
        "page_timeout_seconds": s.crawl_page_timeout_seconds,
        "job_timeout_seconds": s.crawl_job_timeout_seconds,
        "page_retries": s.crawl_page_retries,
        "delay_between_requests_seconds": s.crawl_domain_delay_seconds,
        "respects_robots_txt": True,
        "private_networks_allowed": s.crawl_allow_private_networks,
        "allowed_ports": s.crawl_allowed_ports,
        "user_agent": s.crawl_user_agent,
        "search_provider": s.search_provider,
        "source": "Environment variables (.env); restart the workers after changing them.",
    }
