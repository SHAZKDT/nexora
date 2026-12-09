import enum
import uuid

from sqlalchemy import Boolean, Enum, ForeignKey, Index, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class CompanyStatus(enum.StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class WebsiteSource(enum.StrEnum):
    UPLOADED = "uploaded"  # supplied in an imported file
    MANUAL = "manual"  # entered by a salesperson
    DISCOVERED = "discovered"  # found by an approved search provider


def _str_enum(enum_cls: type[enum.StrEnum], name: str) -> Enum:
    # Stored as VARCHAR + CHECK constraint (portable, easy to extend in migrations).
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda members: [m.value for m in members],
    )


class Company(TimestampMixin, Base):
    """The central entity. Everything else (websites, crawls, reports, opportunities) hangs off it."""

    __tablename__ = "companies"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Deterministic key used for duplicate detection when no domain is known.
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    # Normalized host (no scheme, no "www.") of the main website; unique when present.
    primary_domain: Mapped[str | None] = mapped_column(String(253), unique=True, nullable=True)
    country: Mapped[str | None] = mapped_column(String(100))
    city: Mapped[str | None] = mapped_column(String(100))
    # Industry as supplied by the user/source file. AI-derived industries are stored separately later.
    industry_input: Mapped[str | None] = mapped_column(String(255))
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[CompanyStatus] = mapped_column(
        _str_enum(CompanyStatus, "company_status"), default=CompanyStatus.ACTIVE, nullable=False
    )

    websites: Mapped[list["CompanyWebsite"]] = relationship(
        back_populates="company", cascade="all, delete-orphan", order_by="CompanyWebsite.created_at"
    )

    __table_args__ = (Index("ix_companies_normalized_name_country", "normalized_name", "country"),)


class CompanyWebsite(TimestampMixin, Base):
    __tablename__ = "company_websites"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    domain: Mapped[str] = mapped_column(String(253), nullable=False, index=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source: Mapped[WebsiteSource] = mapped_column(_str_enum(WebsiteSource, "website_source"), nullable=False)
    # True only once a human or a verification step has confirmed the site belongs to the company.
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    company: Mapped[Company] = relationship(back_populates="websites")

    __table_args__ = (UniqueConstraint("company_id", "domain", name="uq_company_websites_company_domain"),)
