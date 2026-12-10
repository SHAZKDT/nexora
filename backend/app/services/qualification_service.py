"""ICP versions, our product catalogue, and lead qualification.

ICP versions are never edited: saving creates the next version. Activating a version (new or old)
and changing the product catalogue both trigger recalculation of every company. A company whose
inputs did not change keeps its existing result (same input hash), so recalculation is cheap and
results are reproducible.
"""

import logging
import uuid

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.models.company import Company
from app.models.icp import ICPConfiguration, ProductAndService
from app.models.research import CompanyResearch, LeadQualification
from app.qualification.criteria import ICPCriteria
from app.qualification.engine import ENGINE_VERSION, CompanyFacts, ProductFacts, ResearchFacts, qualify
from app.qualification.normalize import country_code, parse_range, region_countries
from app.repositories.audit_repository import AuditRepository
from app.services.errors import ConflictError, InvalidFieldError, NotFoundError

logger = logging.getLogger(__name__)

RESEARCH_LISTS = (
    "products_and_services",
    "industries_served",
    "customer_segments",
    "locations",
    "technologies",
    "operational_signals",
    "growth_signals",
    "expansion_signals",
    "hiring_signals",
    "digital_transformation_signals",
    "potential_challenges",
    "unknown_information",
)


def validate_criteria(criteria: ICPCriteria) -> None:
    """Reject values the engine could not use, so a typo never silently drops a rule."""
    bad_countries = [c for c in criteria.target_countries if not country_code(c)]
    if bad_countries:
        raise InvalidFieldError("target_countries", f"Unknown country: {', '.join(bad_countries)}")
    bad_regions = [r for r in criteria.target_regions if region_countries(r) is None]
    if bad_regions:
        raise InvalidFieldError("target_regions", f"Unknown region: {', '.join(bad_regions)}")
    for name in ("preferred_company_sizes", "revenue_ranges"):
        bad = [v for v in getattr(criteria, name) if parse_range(v) is None]
        if bad:
            raise InvalidFieldError(name, f"Not a range (e.g. 51-200, 1000+, $10M-$50M): {', '.join(bad)}")
    for index, rule in enumerate(criteria.disqualification_rules):
        if rule.field == "country" and (bad := [v for v in rule.values if not country_code(v)]):
            raise InvalidFieldError(f"disqualification_rules[{index}]", f"Unknown country: {', '.join(bad)}")
        if rule.field == "region" and (bad := [v for v in rule.values if region_countries(v) is None]):
            raise InvalidFieldError(f"disqualification_rules[{index}]", f"Unknown region: {', '.join(bad)}")
        if rule.field in ("employee_range", "revenue_range") and (
            bad := [v for v in rule.values if parse_range(v) is None]
        ):
            raise InvalidFieldError(f"disqualification_rules[{index}]", f"Not a range: {', '.join(bad)}")


class QualificationService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.audit = AuditRepository(session)

    # ---- ICP versions ------------------------------------------------------------------------

    def active_icp(self) -> ICPConfiguration | None:
        return self.session.scalars(select(ICPConfiguration).where(ICPConfiguration.is_active.is_(True))).first()

    def get_icp(self, icp_id: uuid.UUID) -> ICPConfiguration:
        icp = self.session.get(ICPConfiguration, icp_id)
        if icp is None:
            raise NotFoundError("ICP version not found", icp_id=icp_id)
        return icp

    def list_icps(self) -> list[ICPConfiguration]:
        return list(
            self.session.scalars(
                select(ICPConfiguration).order_by(ICPConfiguration.name, ICPConfiguration.version.desc())
            ).all()
        )

    def create_icp(
        self,
        *,
        name: str,
        criteria: ICPCriteria,
        description: str | None,
        change_note: str | None,
        activate: bool,
        actor: str,
    ) -> ICPConfiguration:
        validate_criteria(criteria)
        latest = self.session.scalar(select(func.max(ICPConfiguration.version)).where(ICPConfiguration.name == name))
        icp = ICPConfiguration(
            name=name,
            version=(latest or 0) + 1,
            description=description,
            change_note=change_note,
            criteria=criteria.model_dump(mode="json"),
            created_by=actor,
            is_active=False,
        )
        self.session.add(icp)
        self.session.flush()
        self.audit.record(
            actor=actor,
            action="icp.version_created",
            entity_type="icp",
            entity_id=str(icp.id),
            details={"name": name, "version": icp.version, "change_note": change_note},
        )
        if activate:
            self._activate(icp, actor)
        self.session.commit()
        return icp

    def activate_icp(self, icp_id: uuid.UUID, *, actor: str) -> ICPConfiguration:
        icp = self.get_icp(icp_id)
        if icp.is_active:
            raise ConflictError("This ICP version is already active.", reason="already_active")
        self._activate(icp, actor)
        self.session.commit()
        return icp

    def _activate(self, icp: ICPConfiguration, actor: str) -> None:
        self.session.execute(
            update(ICPConfiguration).where(ICPConfiguration.is_active.is_(True)).values(is_active=False)
        )
        self.session.flush()
        icp.is_active = True
        self.audit.record(
            actor=actor,
            action="icp.activated",
            entity_type="icp",
            entity_id=str(icp.id),
            details={"name": icp.name, "version": icp.version},
        )

    # ---- products ----------------------------------------------------------------------------

    def list_products(self, *, include_inactive: bool = True) -> list[ProductAndService]:
        stmt = select(ProductAndService).order_by(func.lower(ProductAndService.name))
        if not include_inactive:
            stmt = stmt.where(ProductAndService.is_active.is_(True))
        return list(self.session.scalars(stmt).all())

    def get_product(self, product_id: uuid.UUID) -> ProductAndService:
        product = self.session.get(ProductAndService, product_id)
        if product is None:
            raise NotFoundError("Product not found", product_id=product_id)
        return product

    def save_product(self, data: dict, *, actor: str, product_id: uuid.UUID | None = None) -> ProductAndService:
        product = self.get_product(product_id) if product_id else ProductAndService()
        clash = self.session.scalars(
            select(ProductAndService).where(
                func.lower(ProductAndService.name) == data.get("name", product.name or "").lower(),
                ProductAndService.id != (product.id or uuid.uuid4()),
            )
        ).first()
        if clash and "name" in data:
            raise ConflictError("A product with this name already exists.", reason="duplicate_name")
        for key, value in data.items():
            setattr(product, key, value)
        if product_id is None:
            self.session.add(product)
        self.session.flush()
        self.audit.record(
            actor=actor,
            action="product.saved",
            entity_type="product",
            entity_id=str(product.id),
            details={"fields": sorted(data)},
        )
        self.session.commit()
        return product

    def delete_product(self, product_id: uuid.UUID, *, actor: str) -> None:
        product = self.get_product(product_id)
        self.session.delete(product)
        self.audit.record(
            actor=actor, action="product.deleted", entity_type="product", entity_id=str(product_id), details=None
        )
        self.session.commit()

    # ---- qualification -----------------------------------------------------------------------

    def _inputs(self, company: Company) -> tuple[CompanyFacts, ResearchFacts | None, CompanyResearch | None]:
        facts = CompanyFacts(
            company_name=company.company_name,
            industry=company.industry,
            country=company.country,
            city=company.city,
            employee_range=company.employee_range,
            revenue_range=company.revenue_range,
            description=company.company_description,
        )
        research = self.session.scalars(
            select(CompanyResearch)
            .where(CompanyResearch.company_id == company.id)
            .order_by(CompanyResearch.created_at.desc(), CompanyResearch.id)
        ).first()
        if research is None:
            return facts, None, None
        research_facts = ResearchFacts(
            research_id=str(research.id),
            summary=research.research_summary or "",
            business_model=research.business_model or "",
            lists={name: list(getattr(research, name) or []) for name in RESEARCH_LISTS},
            evidence=[{"verification": e.get("verification")} for e in research.evidence_references or []],
        )
        return facts, research_facts, research

    def _products(self) -> list[ProductFacts]:
        return [
            ProductFacts(
                name=p.name,
                keywords=tuple(p.keywords or []),
                problems_solved=tuple(p.problems_solved or []),
                target_industries=tuple(p.target_industries or []),
            )
            for p in self.list_products(include_inactive=False)
        ]

    def qualify_company(
        self, company: Company, icp: ICPConfiguration, products: list[ProductFacts] | None = None
    ) -> tuple[LeadQualification, bool]:
        """Score one company. Returns (qualification, changed). Unchanged inputs keep the old row."""
        facts, research_facts, research = self._inputs(company)
        criteria = ICPCriteria.model_validate(icp.criteria)
        outcome = qualify(
            icp_id=str(icp.id),
            icp_name=icp.name,
            icp_version=icp.version,
            icp=criteria,
            company=facts,
            research=research_facts,
            products=self._products() if products is None else products,
        )
        current = self.session.scalars(
            select(LeadQualification).where(
                LeadQualification.company_id == company.id,
                LeadQualification.icp_configuration_id == icp.id,
                LeadQualification.is_current.is_(True),
            )
        ).first()
        if current is not None and current.input_hash == outcome.input_hash:
            return current, False

        self.session.execute(
            update(LeadQualification)
            .where(LeadQualification.company_id == company.id, LeadQualification.is_current.is_(True))
            .values(is_current=False)
        )
        qualification = LeadQualification(
            company_id=company.id,
            icp_configuration_id=icp.id,
            icp_version=icp.version,
            company_research_id=research.id if research else None,
            icp_score=outcome.score,
            qualification_status=outcome.status,
            coverage=outcome.coverage,
            score_breakdown=outcome.breakdown(),
            disqualification_reasons=outcome.disqualifications or None,
            signal_adjustments=outcome.adjustments or None,
            positive_signals=outcome.positive_signals,
            negative_signals=outcome.negative_signals,
            missing_information=outcome.missing_information,
            explanation=outcome.explanation,
            input_hash=outcome.input_hash,
            engine_version=ENGINE_VERSION,
            is_current=True,
        )
        self.session.add(qualification)
        self.session.flush()
        return qualification, True

    def qualify_one(self, company_id: uuid.UUID) -> LeadQualification:
        icp = self._require_active()
        company = self.session.get(Company, company_id)
        if company is None or company.deleted_at is not None:
            raise NotFoundError("Company not found", company_id=company_id)
        qualification, _ = self.qualify_company(company, icp)
        self.session.commit()
        return qualification

    def recalculate_all(self) -> dict[str, int]:
        icp = self.active_icp()
        if icp is None:
            return {"evaluated": 0, "changed": 0, "unchanged": 0}
        products = self._products()
        evaluated = changed = 0
        company_ids = self.session.scalars(select(Company.id).where(Company.deleted_at.is_(None))).all()
        for company_id in company_ids:
            company = self.session.get(Company, company_id)
            _, was_changed = self.qualify_company(company, icp, products)
            evaluated += 1
            changed += was_changed
            if evaluated % 100 == 0:
                self.session.commit()
        self.session.commit()
        result = {"evaluated": evaluated, "changed": changed, "unchanged": evaluated - changed}
        logger.info("qualification recalculated", extra={"icp_version": icp.version, **result})
        return result

    def _require_active(self) -> ICPConfiguration:
        icp = self.active_icp()
        if icp is None:
            raise ConflictError(
                "No ICP is active yet. Configure the Ideal Customer Profile first.", reason="no_active_icp"
            )
        return icp

    # ---- reading -----------------------------------------------------------------------------

    def current_for_company(self, company_id: uuid.UUID) -> tuple[LeadQualification | None, list[LeadQualification]]:
        rows = list(
            self.session.scalars(
                select(LeadQualification)
                .where(LeadQualification.company_id == company_id)
                .order_by(LeadQualification.created_at.desc(), LeadQualification.id)
                .limit(20)
            ).all()
        )
        current = next((r for r in rows if r.is_current), None)
        return current, rows

    def table(
        self,
        *,
        status: str | None,
        min_score: float | None,
        max_score: float | None,
        search: str | None,
        sort: str,
        limit: int,
        offset: int,
    ) -> tuple[list[LeadQualification], int, ICPConfiguration | None]:
        icp = self.active_icp()
        if icp is None:
            return [], 0, None
        stmt = (
            select(LeadQualification)
            .join(Company, Company.id == LeadQualification.company_id)
            .where(
                LeadQualification.is_current.is_(True),
                LeadQualification.icp_configuration_id == icp.id,
                Company.deleted_at.is_(None),
            )
        )
        if status:
            stmt = stmt.where(LeadQualification.qualification_status == status)
        if min_score is not None:
            stmt = stmt.where(LeadQualification.icp_score >= min_score)
        if max_score is not None:
            stmt = stmt.where(LeadQualification.icp_score <= max_score)
        if search:
            pattern = f"%{search.lower()}%"
            stmt = stmt.where(
                or_(func.lower(Company.company_name).like(pattern), func.lower(Company.primary_domain).like(pattern))
            )
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        fit_rank = case(
            {"strong_fit": 0, "potential_fit": 1, "weak_fit": 2, "needs_review": 3, "disqualified": 4},
            value=LeadQualification.qualification_status,
            else_=5,
        )
        order = {
            # Status first, so a high score built on little known data does not outrank a real fit.
            "best_fit": (fit_rank, LeadQualification.icp_score.desc().nulls_last(), func.lower(Company.company_name)),
            "-icp_score": (LeadQualification.icp_score.desc().nulls_last(), func.lower(Company.company_name)),
            "icp_score": (LeadQualification.icp_score.asc().nulls_last(), func.lower(Company.company_name)),
            "company_name": (func.lower(Company.company_name),),
            "-created_at": (LeadQualification.created_at.desc(),),
            "-coverage": (LeadQualification.coverage.desc().nulls_last(), func.lower(Company.company_name)),
        }[sort]
        items = self.session.scalars(
            stmt.options(selectinload(LeadQualification.company))
            .order_by(*order, LeadQualification.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return list(items), total, icp

    def status_counts(self) -> dict[str, int]:
        icp = self.active_icp()
        if icp is None:
            return {}
        rows = self.session.execute(
            select(LeadQualification.qualification_status, func.count())
            .join(Company, Company.id == LeadQualification.company_id)
            .where(
                LeadQualification.is_current.is_(True),
                LeadQualification.icp_configuration_id == icp.id,
                Company.deleted_at.is_(None),
            )
            .group_by(LeadQualification.qualification_status)
        ).all()
        return {str(status.value if hasattr(status, "value") else status): count for status, count in rows}
