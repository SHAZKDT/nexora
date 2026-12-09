import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.types import str_enum
from app.models.enums import ContactSource

if TYPE_CHECKING:
    from app.models.company import Company


class Contact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A person at a company. Only ever recorded from a real source; never generated."""

    __tablename__ = "contacts"

    company_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    job_title: Mapped[str | None] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(50))
    linkedin_url: Mapped[str | None] = mapped_column(String(2048))
    source: Mapped[ContactSource] = mapped_column(str_enum(ContactSource, "contact_source"), nullable=False)
    # Required when source is "website": the page the contact was published on.
    source_document_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("source_documents.id", ondelete="SET NULL"), index=True
    )

    company: Mapped["Company"] = relationship(back_populates="contacts")

    __table_args__ = (
        CheckConstraint("source <> 'website' OR source_document_id IS NOT NULL", name="website_contact_needs_source"),
        Index("ix_contacts_email", "email"),
    )
