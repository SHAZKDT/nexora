import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.company import Company, CompanyWebsite


class CompanyRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, company_id: uuid.UUID) -> Company | None:
        stmt = select(Company).options(selectinload(Company.websites)).where(Company.id == company_id)
        return self.session.scalars(stmt).first()

    def find_by_domain(self, domain: str) -> Company | None:
        stmt = (
            select(Company)
            .outerjoin(CompanyWebsite)
            .where(or_(Company.primary_domain == domain, CompanyWebsite.domain == domain))
            .limit(1)
        )
        return self.session.scalars(stmt).first()

    def find_by_normalized_name(self, normalized_name: str, country: str | None) -> Company | None:
        stmt = select(Company).where(Company.normalized_name == normalized_name)
        if country:
            stmt = stmt.where(func.lower(Company.country) == country.lower())
        else:
            stmt = stmt.where(Company.country.is_(None))
        return self.session.scalars(stmt.limit(1)).first()

    def list(self, *, search: str | None, limit: int, offset: int) -> tuple[list[Company], int]:
        stmt = select(Company)
        if search:
            pattern = f"%{search.lower()}%"
            stmt = stmt.where(
                or_(func.lower(Company.name).like(pattern), func.lower(Company.primary_domain).like(pattern))
            )
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = self.session.scalars(
            stmt.options(selectinload(Company.websites)).order_by(Company.created_at.desc()).limit(limit).offset(offset)
        ).all()
        return list(items), total

    def add(self, company: Company) -> Company:
        self.session.add(company)
        self.session.flush()
        return company
