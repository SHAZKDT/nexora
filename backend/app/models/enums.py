"""Enumerations shared across models and API schemas."""

import enum


class CompanyStatus(enum.StrEnum):
    ACTIVE = "active"
    ARCHIVED = "archived"


class DuplicateStatus(enum.StrEnum):
    """Duplicates are never merged automatically; uncertain matches wait for a person."""

    NONE = "none"
    POSSIBLE_DUPLICATE = "possible_duplicate"  # same normalized name as another company
    REVIEWED_DISTINCT = "reviewed_distinct"  # a person confirmed it is a different company


class WebsiteType(enum.StrEnum):
    PRIMARY = "primary"
    SECONDARY = "secondary"
    REGIONAL = "regional"
    PRODUCT = "product"
    OTHER = "other"


class WebsiteSource(enum.StrEnum):
    UPLOADED = "uploaded"  # supplied in an imported file
    MANUAL = "manual"  # entered by a salesperson
    DISCOVERED = "discovered"  # found by an approved search provider


class VerificationStatus(enum.StrEnum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"  # confirmed to belong to the company
    REJECTED = "rejected"  # confirmed not to belong to the company


class UserRole(enum.StrEnum):
    ADMIN = "admin"
    MANAGER = "manager"
    SALES = "sales"


class JobStatus(enum.StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class SourceType(enum.StrEnum):
    WEBSITE_PAGE = "website_page"
    UPLOADED_FILE = "uploaded_file"
    SEARCH_RESULT = "search_result"
    MANUAL_NOTE = "manual_note"


class CrawlStatus(enum.StrEnum):
    FETCHED = "fetched"
    FAILED = "failed"
    BLOCKED_BY_ROBOTS = "blocked_by_robots"
    SKIPPED = "skipped"  # e.g. irrelevant page, unsupported content type, unchanged content


class ConfidenceLevel(enum.StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"  # not enough evidence to judge


class QualificationStatus(enum.StrEnum):
    QUALIFIED = "qualified"
    PARTIALLY_QUALIFIED = "partially_qualified"
    NOT_QUALIFIED = "not_qualified"
    NEEDS_REVIEW = "needs_review"


class Priority(enum.StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ReviewStatus(enum.StrEnum):
    """AI-generated opportunities are hypotheses until a salesperson reviews them."""

    PENDING_REVIEW = "pending_review"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    NEEDS_MORE_INFO = "needs_more_info"


class ContactSource(enum.StrEnum):
    UPLOADED = "uploaded"
    MANUAL = "manual"
    WEBSITE = "website"  # published on the company's own site; must link to a SourceDocument
