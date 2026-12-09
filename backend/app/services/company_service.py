import logging
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.company import Company, CompanyWebsite, WebsiteSource
from app.repositories.audit_repository import AuditRepository
from app.repositories.company_repository import CompanyRepository
from app.schemas.company import CompanyCreate
from app.services.normalization import normalize_company_name, normalize_website

logger = logging.getLogger(__name__)


class DuplicateCompanyError(Exception):
    def __init__(self, existing: Company, reason: str) -> None:
        super().__init__(reason)
        self.existing = existing
        self.reason = reason


class CompanyService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.companies = CompanyRepository(session)
        self.audit = AuditRepository(session)

    def get(self, company_id: uuid.UUID) -> Company | None:
        return self.companies.get(company_id)

    def list(self, *, search: str | None, limit: int, offset: int) -> tuple[list[Company], int]:
        return self.companies.list(search=search, limit=limit, offset=offset)

    def find_duplicate(self, data: CompanyCreate) -> tuple[Company, str] | None:
        """Deterministic duplicate check: same domain, else same normalized name in the same country."""
        if data.website:
            _, domain = normalize_website(data.website)
            existing = self.companies.find_by_domain(domain)
            if existing:
                return existing, f"A company with domain {domain} already exists"
        existing = self.companies.find_by_normalized_name(normalize_company_name(data.name), data.country)
        if existing:
            return existing, "A company with the same name and country already exists"
        return None

    def create(self, data: CompanyCreate, *, actor: str, source: WebsiteSource = WebsiteSource.MANUAL) -> Company:
        """Create a company. Raises InvalidURLError for bad websites and DuplicateCompanyError for duplicates."""
        url = domain = None
        if data.website:
            url, domain = normalize_website(data.website)

        duplicate = self.find_duplicate(data)
        if duplicate:
            raise DuplicateCompanyError(*duplicate)

        company = Company(
            name=data.name,
            normalized_name=normalize_company_name(data.name),
            primary_domain=domain,
            country=data.country,
            city=data.city,
            industry_input=data.industry,
            notes=data.notes,
        )
        if url and domain:
            company.websites.append(CompanyWebsite(url=url, domain=domain, is_primary=True, source=source))

        try:
            self.companies.add(company)
        except IntegrityError as exc:  # concurrent insert of the same domain
            self.session.rollback()
            existing = self.companies.find_by_domain(domain) if domain else None
            if existing:
                raise DuplicateCompanyError(existing, f"A company with domain {domain} already exists") from exc
            raise

        self.audit.record(
            actor=actor,
            action="company.created",
            entity_type="company",
            entity_id=str(company.id),
            details={"name": company.name, "domain": domain},
        )
        self.session.commit()
        logger.info("company created", extra={"company_id": str(company.id), "domain": domain})
        return self.companies.get(company.id) or company
