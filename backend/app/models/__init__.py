"""Import every model here so Alembic and metadata.create_all see them."""

from app.models.audit import AuditLog
from app.models.company import Company, CompanyWebsite
from app.models.contact import Contact
from app.models.enums import (
    CompanyStatus,
    ConfidenceLevel,
    ContactSource,
    CrawlStatus,
    DuplicateStatus,
    ImportIssueType,
    ImportStatus,
    JobStatus,
    Priority,
    QualificationStatus,
    ReviewStatus,
    SourceType,
    UserRole,
    VerificationStatus,
    WebsiteSource,
    WebsiteType,
)
from app.models.icp import ICPConfiguration, ProductAndService
from app.models.imports import ImportJob, ImportRowIssue, UploadedFile
from app.models.jobs import CrawlJob, ResearchJob
from app.models.research import CompanyResearch, LeadQualification, Opportunity, SourceDocument
from app.models.user import User

__all__ = [
    "AuditLog",
    "Company",
    "CompanyResearch",
    "CompanyStatus",
    "CompanyWebsite",
    "ConfidenceLevel",
    "Contact",
    "ContactSource",
    "CrawlJob",
    "CrawlStatus",
    "DuplicateStatus",
    "ICPConfiguration",
    "ImportIssueType",
    "ImportJob",
    "ImportRowIssue",
    "ImportStatus",
    "JobStatus",
    "LeadQualification",
    "Opportunity",
    "Priority",
    "ProductAndService",
    "QualificationStatus",
    "ResearchJob",
    "ReviewStatus",
    "SourceDocument",
    "SourceType",
    "UploadedFile",
    "User",
    "UserRole",
    "VerificationStatus",
    "WebsiteSource",
    "WebsiteType",
]
