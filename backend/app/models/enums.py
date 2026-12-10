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


class ImportStatus(enum.StrEnum):
    AWAITING_CONFIRMATION = "awaiting_confirmation"  # uploaded and previewed; mapping not confirmed yet
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"  # finished; individual rows may still have been skipped (see issues)
    FAILED = "failed"  # the import itself could not run (e.g. unreadable file)
    CANCELLED = "cancelled"


class ImportIssueType(enum.StrEnum):
    INVALID_ROW = "invalid_row"  # not imported: failed validation
    DUPLICATE = "duplicate"  # not imported: website domain already belongs to a company
    POSSIBLE_DUPLICATE = "possible_duplicate"  # imported, flagged: same name as an existing company


class SourceType(enum.StrEnum):
    WEBSITE_PAGE = "website_page"
    UPLOADED_FILE = "uploaded_file"
    SEARCH_RESULT = "search_result"
    MANUAL_NOTE = "manual_note"


class WebsiteDiscoveryStatus(enum.StrEnum):
    NOT_REQUIRED = "not_required"  # the company has a primary website
    REQUIRED = "required"  # no website: needs discovery (manual, or a search provider once configured)


class CrawlJobStatus(enum.StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"  # every selected page was fetched (or was a duplicate)
    PARTIAL = "partial"  # some pages were fetched, others failed or were blocked
    FAILED = "failed"  # no page could be fetched
    CANCELLED = "cancelled"


class CrawlPageStatus(enum.StrEnum):
    QUEUED = "queued"
    FETCHED = "fetched"  # text stored as a SourceDocument
    DUPLICATE = "duplicate"  # same content as a page already stored for this company
    FAILED = "failed"  # network/HTTP error after retries
    BLOCKED = "blocked"  # robots.txt, login, CAPTCHA/bot check, paywall, off-scope redirect or policy
    SKIPPED = "skipped"  # not fetched: unsupported content, page budget or job ended


class PageCategory(enum.StrEnum):
    """Page kinds in crawl priority order."""

    HOMEPAGE = "homepage"
    ABOUT = "about"
    PRODUCTS = "products"
    SERVICES = "services"
    SOLUTIONS = "solutions"
    INDUSTRIES = "industries"
    CAREERS = "careers"
    NEWS = "news"
    CONTACT = "contact"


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
    STRONG_FIT = "strong_fit"
    POTENTIAL_FIT = "potential_fit"
    WEAK_FIT = "weak_fit"
    DISQUALIFIED = "disqualified"  # a hard rule matched; separate from a low score
    NEEDS_REVIEW = "needs_review"  # too little known to score reliably


class Priority(enum.StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ProblemBasis(enum.StrEnum):
    """How well the business problem behind an opportunity is supported."""

    VERIFIED_FACT = "verified_fact"  # a verified excerpt states it directly
    INFERENCE = "inference"  # reasoned from cited evidence
    HYPOTHESIS = "hypothesis"  # plausible, needs confirming with the company


class RejectionReason(enum.StrEnum):
    NOT_RELEVANT = "not_relevant"
    WRONG_PRODUCT = "wrong_product"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    INCORRECT_FACTS = "incorrect_facts"
    ALREADY_CUSTOMER = "already_customer"
    BAD_TIMING = "bad_timing"
    OTHER = "other"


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
