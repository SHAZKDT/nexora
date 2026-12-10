"""Finding a website for a company that has none, through a configured search provider.

Websites are never guessed or invented. Without a provider nothing happens and the company stays
"website discovery required". With one, results become *unverified, non-primary* candidate
websites that a person must confirm (by making one primary) before anything is crawled.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.connectors.search import SearchProvider
from app.core.config import Settings, get_settings
from app.crawler.policy import PolicyViolation, check_host_name
from app.models.company import CompanyWebsite
from app.models.enums import VerificationStatus, WebsiteDiscoveryStatus, WebsiteSource, WebsiteType
from app.repositories.audit_repository import AuditRepository
from app.services.company_service import CompanyService
from app.services.errors import ServiceError
from app.services.normalization import InvalidURLError, normalize_website


class DiscoveryNotConfigured(ServiceError):
    status_code = 503


@dataclass
class DiscoveryOutcome:
    company_id: uuid.UUID
    candidates: list[CompanyWebsite]
    message: str


class WebsiteDiscoveryService:
    def __init__(self, session: Session, provider: SearchProvider | None, settings: Settings | None = None) -> None:
        self.session = session
        self.provider = provider
        self.settings = settings or get_settings()

    def discover(self, company_id: uuid.UUID, *, actor: str, limit: int = 5) -> DiscoveryOutcome:
        company = CompanyService(self.session).get(company_id)
        if company.website_discovery_status == WebsiteDiscoveryStatus.NOT_REQUIRED:
            return DiscoveryOutcome(company.id, [], "The company already has a website")
        if self.provider is None:
            raise DiscoveryNotConfigured(
                "No approved search provider is configured. Add the website manually.", reason="search_not_configured"
            )

        query = " ".join(
            p for p in (f'"{company.company_name}"', company.city, company.country, "official website") if p
        )
        known = {w.domain for w in company.websites}
        candidates: list[CompanyWebsite] = []
        for result in self.provider.search(query, limit=limit):
            try:
                url, domain = normalize_website(result.url)
                check_host_name(domain, self.settings)  # e.g. social networks and directories are skipped
            except (InvalidURLError, PolicyViolation):
                continue
            if domain in known:
                continue
            known.add(domain)
            site = CompanyWebsite(
                website_url=url,
                domain=domain,
                source=WebsiteSource.DISCOVERED,
                website_type=WebsiteType.OTHER,
                verification_status=VerificationStatus.UNVERIFIED,
            )
            company.websites.append(site)
            candidates.append(site)
        AuditRepository(self.session).record(
            actor=actor,
            action="company.website_discovery",
            entity_type="company",
            entity_id=str(company.id),
            details={"provider": self.provider.name, "candidates": [c.domain for c in candidates]},
        )
        self.session.commit()
        message = (
            f"{len(candidates)} candidate website(s) found; confirm one to use it"
            if candidates
            else "No candidates found"
        )
        return DiscoveryOutcome(company.id, candidates, message)
