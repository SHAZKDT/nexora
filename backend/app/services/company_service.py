"""Company management.

Duplicate rules (deterministic, no AI, never merges):
- Same website domain as an active company: a certain duplicate. Creating it is refused (409).
- Same normalized name, and the same or an unknown country: an uncertain duplicate. The company
  is created but flagged possible_duplicate with a link to the match, for a person to review.
"""

import logging
import uuid
from datetime import datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.models.company import Company, CompanyWebsite
from app.models.enums import DuplicateStatus, WebsiteDiscoveryStatus, WebsiteSource, WebsiteType
from app.models.research import CompanyResearch
from app.repositories.audit_repository import AuditRepository
from app.repositories.company_repository import CompanyRepository
from app.schemas.company import (
    CompanyCreate,
    CompanyFilters,
    CompanySort,
    CompanyUpdate,
    CompanyWebsiteCreate,
    CompanyWebsiteUpdate,
)
from app.services.errors import ConflictError, InvalidFieldError, NotFoundError
from app.services.normalization import (
    InvalidURLError,
    normalize_company_name,
    normalize_linkedin_url,
    normalize_website,
)

logger = logging.getLogger(__name__)

# Plain fields copied as-is from create/update payloads.
_SIMPLE_FIELDS = (
    "industry",
    "country",
    "city",
    "company_description",
    "employee_range",
    "revenue_range",
    "notes",
)


def _website(field: str, raw: str) -> tuple[str, str]:
    try:
        return normalize_website(raw)
    except InvalidURLError as exc:
        raise InvalidFieldError(field, str(exc)) from exc


def _linkedin(raw: str | None) -> str | None:
    if raw is None:
        return None
    try:
        return normalize_linkedin_url(raw)
    except InvalidURLError as exc:
        raise InvalidFieldError("linkedin_url", str(exc)) from exc


def _jsonable(value: object) -> object:
    if isinstance(value, uuid.UUID | datetime):
        return str(value)
    return value


class CompanyService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.companies = CompanyRepository(session)
        self.audit = AuditRepository(session)

    # ---- queries ---------------------------------------------------------------------------

    def get(self, company_id: uuid.UUID) -> Company:
        company = self.companies.get(company_id)
        if company is None:
            raise NotFoundError("Company not found", company_id=company_id)
        return company

    def search(
        self, filters: CompanyFilters, *, sort: CompanySort, limit: int, offset: int
    ) -> tuple[list[Company], int]:
        return self.companies.search(filters, sort=sort, limit=limit, offset=offset)

    def list_research(self, company_id: uuid.UUID, *, limit: int, offset: int) -> tuple[list[CompanyResearch], int]:
        self.get(company_id)
        return self.companies.list_research(company_id, limit=limit, offset=offset)

    # ---- duplicate detection ---------------------------------------------------------------

    def _ensure_domain_free(self, domain: str, *, exclude_id: uuid.UUID | None = None) -> None:
        existing = self.companies.find_by_domain(domain, exclude_id=exclude_id)
        if existing:
            raise ConflictError(
                f"A company with the website domain {domain} already exists",
                reason="duplicate_domain",
                existing_company_id=existing.id,
                existing_company_name=existing.company_name,
            )

    def _evaluate_name_duplicate(self, company: Company) -> None:
        """Flag or unflag a possible duplicate. A person's 'reviewed_distinct' decision is kept."""
        if company.duplicate_status == DuplicateStatus.REVIEWED_DISTINCT:
            return
        matches = self.companies.find_name_matches(company.normalized_name, company.country, exclude_id=company.id)
        # Set the relationship (not just the id) so an already-loaded link is not left stale.
        if matches:
            company.duplicate_status = DuplicateStatus.POSSIBLE_DUPLICATE
            company.possible_duplicate_of = matches[0]
        else:
            company.duplicate_status = DuplicateStatus.NONE
            company.possible_duplicate_of = None

    # ---- websites --------------------------------------------------------------------------

    def _set_primary(self, company: Company, website: CompanyWebsite | None) -> None:
        for site in company.websites:
            if site is not website and site.website_type == WebsiteType.PRIMARY:
                site.website_type = WebsiteType.SECONDARY
        if website is None:
            company.website = None
            company.primary_domain = None
            company.website_discovery_status = WebsiteDiscoveryStatus.REQUIRED
        else:
            website.website_type = WebsiteType.PRIMARY
            company.website = website.website_url
            company.primary_domain = website.domain
            company.website_discovery_status = WebsiteDiscoveryStatus.NOT_REQUIRED

    def _attach_website(
        self, company: Company, url: str, domain: str, *, primary: bool, source: WebsiteSource
    ) -> CompanyWebsite:
        site = next((w for w in company.websites if w.domain == domain), None)
        if site is None:
            site = CompanyWebsite(
                website_url=url,
                domain=domain,
                source=source,
                website_type=WebsiteType.PRIMARY if primary else WebsiteType.SECONDARY,
            )
            company.websites.append(site)
        if primary:
            self._set_primary(company, site)
        return site

    def add_website(self, company_id: uuid.UUID, data: CompanyWebsiteCreate, *, actor: str) -> CompanyWebsite:
        company = self.get(company_id)
        url, domain = _website("website_url", data.website_url)
        if any(w.domain == domain for w in company.websites):
            raise ConflictError(f"This company already has a website on {domain}", reason="website_exists")
        self._ensure_domain_free(domain, exclude_id=company.id)
        site = self._attach_website(
            company, url, domain, primary=data.website_type == WebsiteType.PRIMARY, source=WebsiteSource.MANUAL
        )
        if data.website_type != WebsiteType.PRIMARY:
            site.website_type = data.website_type
        self._commit()
        self._audit(actor, "company.website_added", company, {"domain": domain, "website_type": site.website_type})
        self.session.commit()
        return site

    def update_website(
        self, company_id: uuid.UUID, website_id: uuid.UUID, data: CompanyWebsiteUpdate, *, actor: str
    ) -> CompanyWebsite:
        company = self.get(company_id)
        site = self._find_website(company, website_id)
        changes = {}
        if data.website_type is not None and data.website_type != site.website_type:
            changes["website_type"] = [site.website_type, data.website_type]
            if data.website_type == WebsiteType.PRIMARY:
                self._set_primary(company, site)
            else:
                if site.website_type == WebsiteType.PRIMARY:
                    self._set_primary(company, None)
                site.website_type = data.website_type
        if data.verification_status is not None and data.verification_status != site.verification_status:
            changes["verification_status"] = [site.verification_status, data.verification_status]
            site.verification_status = data.verification_status
        if changes:
            self._commit()
            self._audit(actor, "company.website_updated", company, {"domain": site.domain, "changes": changes})
            self.session.commit()
        return site

    def remove_website(self, company_id: uuid.UUID, website_id: uuid.UUID, *, actor: str) -> None:
        company = self.get(company_id)
        site = self._find_website(company, website_id)
        if site.website_type == WebsiteType.PRIMARY:
            self._set_primary(company, None)
        company.websites.remove(site)
        self._commit()
        self._audit(actor, "company.website_removed", company, {"domain": site.domain})
        self.session.commit()

    @staticmethod
    def _find_website(company: Company, website_id: uuid.UUID) -> CompanyWebsite:
        site = next((w for w in company.websites if w.id == website_id), None)
        if site is None:
            raise NotFoundError("Website not found", website_id=website_id)
        return site

    # ---- commands --------------------------------------------------------------------------

    def create(self, data: CompanyCreate, *, actor: str, source: WebsiteSource = WebsiteSource.MANUAL) -> Company:
        url = domain = None
        if data.website:
            url, domain = _website("website", data.website)
            self._ensure_domain_free(domain)

        company = Company(
            company_name=data.company_name,
            normalized_name=normalize_company_name(data.company_name),
            linkedin_url=_linkedin(data.linkedin_url),
            **{field: getattr(data, field) for field in _SIMPLE_FIELDS},
        )
        self.session.add(company)
        if url and domain:
            self._attach_website(company, url, domain, primary=True, source=source)
        self.session.flush()
        self._evaluate_name_duplicate(company)
        self._commit(domain)

        self._audit(
            actor,
            "company.created",
            company,
            {"company_name": company.company_name, "domain": domain, "duplicate_status": company.duplicate_status},
        )
        self.session.commit()
        logger.info(
            "company created",
            extra={"company_id": str(company.id), "domain": domain, "duplicate_status": company.duplicate_status},
        )
        return self.get(company.id)

    def update(self, company_id: uuid.UUID, data: CompanyUpdate, *, actor: str) -> Company:
        company = self.get(company_id)
        sent = data.model_fields_set
        before = {
            field: getattr(company, field)
            for field in (
                *_SIMPLE_FIELDS,
                "company_name",
                "website",
                "linkedin_url",
                "company_status",
                "duplicate_status",
            )
        }

        if "company_name" in sent and data.company_name:
            company.company_name = data.company_name
            company.normalized_name = normalize_company_name(data.company_name)
        for field in _SIMPLE_FIELDS:
            if field in sent:
                setattr(company, field, getattr(data, field))
        if "linkedin_url" in sent:
            company.linkedin_url = _linkedin(data.linkedin_url)
        if "company_status" in sent and data.company_status:
            company.company_status = data.company_status

        domain = None
        if "website" in sent:
            if data.website:
                url, domain = _website("website", data.website)
                self._ensure_domain_free(domain, exclude_id=company.id)
                self._attach_website(company, url, domain, primary=True, source=WebsiteSource.MANUAL)
            else:
                self._set_primary(company, None)

        if "duplicate_status" in sent and data.duplicate_status:
            company.duplicate_status = data.duplicate_status
        elif sent & {"company_name", "country"}:
            self._evaluate_name_duplicate(company)

        changes = {
            field: [_jsonable(old), _jsonable(getattr(company, field))]
            for field, old in before.items()
            if getattr(company, field) != old
        }
        if not changes:
            return company
        self._commit(domain)
        self._audit(actor, "company.updated", company, {"changes": changes})
        self.session.commit()
        return self.get(company.id)

    def delete(self, company_id: uuid.UUID, *, actor: str) -> None:
        """Soft delete: hidden from the API and duplicate checks; research and audit history stay."""
        company = self.get(company_id)
        company.deleted_at = utcnow()
        self.session.flush()
        # Companies that were flagged because of this one are re-checked against the rest.
        for other in self.companies.flagged_as_duplicate_of(company.id):
            self._evaluate_name_duplicate(other)
        self._audit(actor, "company.deleted", company, {"company_name": company.company_name})
        self.session.commit()

    # ---- helpers ---------------------------------------------------------------------------

    def _commit(self, domain: str | None = None) -> None:
        """Flush, turning a race on the unique domain index into the same 409 as the normal check."""
        try:
            self.session.flush()
        except IntegrityError as exc:
            self.session.rollback()
            if domain:
                existing = self.companies.find_by_domain(domain)
                if existing:
                    raise ConflictError(
                        f"A company with the website domain {domain} already exists",
                        reason="duplicate_domain",
                        existing_company_id=existing.id,
                        existing_company_name=existing.company_name,
                    ) from exc
            raise

    def _audit(self, actor: str, action: str, company: Company, details: dict) -> None:
        self.audit.record(
            actor=actor,
            action=action,
            entity_type="company",
            entity_id=str(company.id),
            details={k: _jsonable(v) for k, v in details.items()},
        )
