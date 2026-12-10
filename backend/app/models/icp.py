import uuid

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import JSONType

_ACTIVE = text("is_active")


class ICPConfiguration(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A versioned Ideal Customer Profile. Scores record the version they were computed with.

    Versions are immutable once used: change the ICP by adding a new version. At most one
    configuration is active at a time.
    """

    __tablename__ = "icp_configurations"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # The profile itself: app.qualification.criteria.ICPCriteria serialized as JSON.
    criteria: Mapped[dict] = mapped_column(JSONType, nullable=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    created_by: Mapped[str | None] = mapped_column(String(255))  # display identity until accounts exist
    change_note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_icp_configurations_name_version"),
        Index(
            "uq_icp_configurations_single_active",
            "is_active",
            unique=True,
            postgresql_where=_ACTIVE,
            sqlite_where=_ACTIVE,
        ),
    )


class ProductAndService(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Something we sell. Opportunities are matched against these."""

    __tablename__ = "products_and_services"

    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    category: Mapped[str | None] = mapped_column(String(100), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    target_industries: Mapped[list | None] = mapped_column(JSONType)
    problems_solved: Mapped[list | None] = mapped_column(JSONType)
    # Deterministic keyword matching runs before any AI is involved.
    keywords: Mapped[list | None] = mapped_column(JSONType)
    target_company_types: Mapped[list | None] = mapped_column(JSONType)  # e.g. "manufacturer", "3PL"
    business_outcomes: Mapped[list | None] = mapped_column(JSONType)  # what customers gain
    operational_challenges: Mapped[list | None] = mapped_column(JSONType)  # challenges it addresses
    # When any of these is found for a company, this product is not suggested to it.
    disqualifying_conditions: Mapped[list | None] = mapped_column(JSONType)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
