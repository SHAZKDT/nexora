import uuid

from sqlalchemy import Select, exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.company import Company, CompanyWebsite
from app.models.research import CompanyResearch
from app.schemas.company import CompanyFilters, CompanySort
from app.services import company_overview as overview

_SORTS = {
    CompanySort.CREATED_DESC: (Company.created_at.desc(), Company.id),
    CompanySort.CREATED_ASC: (Company.created_at.asc(), Company.id),
    CompanySort.UPDATED_DESC: (Company.updated_at.desc(), Company.id),
    CompanySort.NAME_ASC: (func.lower(Company.company_name).asc(), Company.id),
    CompanySort.NAME_DESC: (func.lower(Company.company_name).desc(), Company.id),
}


def _active() -> Select[tuple[Company]]:
    """Companies that are not soft-deleted."""
    return select(Company).where(Company.deleted_at.is_(None))


class CompanyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, company_id: uuid.UUID) -> Company | None:
        stmt = (
            _active()
            .options(selectinload(Company.websites), selectinload(Company.possible_duplicate_of))
            .where(Company.id == company_id)
        )
        return self.session.scalars(stmt).first()

    def find_by_domain(self, domain: str, *, exclude_id: uuid.UUID | None = None) -> Company | None:
        """Active company whose primary domain or any website uses this domain."""
        has_site = exists().where(CompanyWebsite.company_id == Company.id, CompanyWebsite.domain == domain)
        stmt = _active().where(or_(Company.primary_domain == domain, has_site))
        if exclude_id:
            stmt = stmt.where(Company.id != exclude_id)
        return self.session.scalars(stmt.order_by(Company.created_at).limit(1)).first()

    def find_name_matches(
        self, normalized_name: str, country: str | None, *, exclude_id: uuid.UUID | None = None
    ) -> list[Company]:
        """Active companies with the same normalized name whose country is the same or unknown.

        Different known countries are treated as different companies (e.g. national subsidiaries).
        """
        stmt = _active().where(Company.normalized_name == normalized_name)
        if country:
            stmt = stmt.where(or_(Company.country.is_(None), func.lower(Company.country) == country.lower()))
        if exclude_id:
            stmt = stmt.where(Company.id != exclude_id)
        return list(self.session.scalars(stmt.order_by(Company.created_at)).all())

    def flagged_as_duplicate_of(self, company_id: uuid.UUID) -> list[Company]:
        return list(self.session.scalars(_active().where(Company.possible_duplicate_of_id == company_id)).all())

    def search(
        self, filters: CompanyFilters, *, sort: CompanySort, limit: int, offset: int
    ) -> tuple[list[Company], int]:
        stmt = _active()
        if filters.search:
            pattern = f"%{filters.search.lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(Company.company_name).like(pattern),
                    Company.normalized_name.like(pattern),
                    func.lower(Company.primary_domain).like(pattern),
                )
            )
        for column, value in (
            (Company.country, filters.country),
            (Company.city, filters.city),
            (Company.industry, filters.industry),
        ):
            if value:
                stmt = stmt.where(func.lower(column) == value.lower())
        if filters.company_status:
            stmt = stmt.where(Company.company_status == filters.company_status)
        if filters.duplicate_status:
            stmt = stmt.where(Company.duplicate_status == filters.duplicate_status)
        if filters.has_website is not None:
            stmt = stmt.where(Company.website.is_not(None) if filters.has_website else Company.website.is_(None))
        qualification = overview.current_qualification()
        stmt = stmt.outerjoin(qualification, qualification.c.company_id == Company.id)
        stmt = overview.apply_status_filters(
            stmt,
            research_status=filters.research_status,
            opportunity_status=filters.opportunity_status,
            qualification=qualification,
            qualification_status=filters.qualification_status,
            min_icp_score=filters.min_icp_score,
            max_icp_score=filters.max_icp_score,
        )
        order = {
            CompanySort.ICP_DESC: (qualification.c.q_score.desc().nulls_last(), Company.id),
            CompanySort.ICP_ASC: (qualification.c.q_score.asc().nulls_last(), Company.id),
        }.get(sort) or _SORTS[sort]

        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = self.session.scalars(
            stmt.options(selectinload(Company.websites), selectinload(Company.possible_duplicate_of))
            .order_by(*order)
            .limit(limit)
            .offset(offset)
        ).all()
        return list(items), total

    def list_research(self, company_id: uuid.UUID, *, limit: int, offset: int) -> tuple[list[CompanyResearch], int]:
        base = select(CompanyResearch).where(CompanyResearch.company_id == company_id)
        total = self.session.scalar(select(func.count()).select_from(base.subquery())) or 0
        items = self.session.scalars(
            base.order_by(CompanyResearch.created_at.desc(), CompanyResearch.id).limit(limit).offset(offset)
        ).all()
        return list(items), total

    def add(self, entity: object) -> None:
        self.session.add(entity)
        self.session.flush()
