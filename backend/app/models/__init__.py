"""Import every model here so Alembic and metadata.create_all see them."""

from app.models.audit import AuditLog
from app.models.company import Company, CompanyWebsite
from app.models.contact import Contact
from app.models.enums import (
    CompanyStatus,
    ConfidenceLevel,
    ContactSource,
    CrawlJobStatus,
    CrawlPageStatus,
    CrawlStatus,
    DuplicateStatus,
    ImportIssueType,
    ImportStatus,
    JobStatus,
    PageCategory,
    Priority,
    ProblemBasis,
    QualificationStatus,
    RejectionReason,
    ReviewStatus,
    SourceType,
    UserRole,
    VerificationStatus,
    WebsiteDiscoveryStatus,
    WebsiteSource,
    WebsiteType,
)
from app.models.icp import ICPConfiguration, ProductAndService
from app.models.imports import ImportJob, ImportRowIssue, UploadedFile
from app.models.jobs import CrawlJob, CrawlPage, ResearchJob
from app.models.research import CompanyResearch, LeadQualification, Opportunity, SourceDocument
from app.models.user import OrganizationProfile, User, UserSession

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
    "CrawlJobStatus",
    "CrawlPage",
    "CrawlPageStatus",
    "CrawlStatus",
    "DuplicateStatus",
    "ICPConfiguration",
    "ImportIssueType",
    "ImportJob",
    "ImportRowIssue",
    "ImportStatus",
    "JobStatus",
    "LeadQualification",
    "PageCategory",
    "Opportunity",
    "Priority",
    "ProblemBasis",
    "ProductAndService",
    "QualificationStatus",
    "RejectionReason",
    "ResearchJob",
    "ReviewStatus",
    "SourceDocument",
    "SourceType",
    "UploadedFile",
    "OrganizationProfile",
    "User",
    "UserSession",
    "UserRole",
    "VerificationStatus",
    "WebsiteDiscoveryStatus",
    "WebsiteSource",
    "WebsiteType",
]
