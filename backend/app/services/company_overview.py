"""Per-company status for the salesperson's company list, computed in SQL so it can be filtered,
sorted and paged.

research_status (first that applies):
  in_progress  a crawl or AI research job is pending or running
  researched   AI research exists
  failed       a crawl or AI research job failed and there is no research yet
  crawled      website pages are stored but not analysed yet
  not_started  nothing has been done yet

opportunity_status: to_review (any pending or needs-more-info), accepted (any accepted), rejected
(only rejected ones), none.

ICP: the current qualification under the active ICP version (no active ICP: not scored).
"""

import uuid

from sqlalchemy import Select, case, exists, func, select
from sqlalchemy.orm import Session

from app.models.company import Company
from app.models.enums import CrawlJobStatus, CrawlStatus, JobStatus, ReviewStatus
from app.models.icp import ICPConfiguration
from app.models.jobs import CrawlJob, ResearchJob
from app.models.research import CompanyResearch, LeadQualification, Opportunity, SourceDocument

RESEARCH_STATUSES = ("in_progress", "researched", "failed", "crawled", "not_started")
OPPORTUNITY_STATUSES = ("to_review", "accepted", "rejected", "none")

_ACTIVE_ICP = select(ICPConfiguration.id).where(ICPConfiguration.is_active.is_(True)).limit(1).scalar_subquery()


def _in_progress():  # noqa: ANN202
    return exists().where(
        CrawlJob.company_id == Company.id, CrawlJob.status.in_((CrawlJobStatus.PENDING, CrawlJobStatus.RUNNING))
    ) | exists().where(
        ResearchJob.company_id == Company.id,
        ResearchJob.kind == "company_research",
        ResearchJob.status.in_((JobStatus.PENDING, JobStatus.RUNNING)),
    )


def _researched():  # noqa: ANN202
    return exists().where(CompanyResearch.company_id == Company.id)


def _failed():  # noqa: ANN202
    return exists().where(CrawlJob.company_id == Company.id, CrawlJob.status == CrawlJobStatus.FAILED) | exists().where(
        ResearchJob.company_id == Company.id,
        ResearchJob.kind == "company_research",
        ResearchJob.status == JobStatus.FAILED,
    )


def _crawled():  # noqa: ANN202
    return exists().where(SourceDocument.company_id == Company.id, SourceDocument.crawl_status == CrawlStatus.FETCHED)


def research_status_expr():  # noqa: ANN201
    return case(
        (_in_progress(), "in_progress"),
        (_researched(), "researched"),
        (_failed(), "failed"),
        (_crawled(), "crawled"),
        else_="not_started",
    )


def _opportunity(statuses: tuple[ReviewStatus, ...]):  # noqa: ANN202
    return exists().where(
        Opportunity.company_id == Company.id, Opportunity.is_active.is_(True), Opportunity.review_status.in_(statuses)
    )


def opportunity_status_expr():  # noqa: ANN201
    return case(
        (_opportunity((ReviewStatus.PENDING_REVIEW, ReviewStatus.NEEDS_MORE_INFO)), "to_review"),
        (_opportunity((ReviewStatus.ACCEPTED,)), "accepted"),
        (_opportunity((ReviewStatus.REJECTED,)), "rejected"),
        else_="none",
    )


def current_qualification():  # noqa: ANN201
    """Subquery: company_id, status, score of the current qualification under the active ICP."""
    return (
        select(
            LeadQualification.company_id.label("company_id"),
            LeadQualification.qualification_status.label("q_status"),
            LeadQualification.icp_score.label("q_score"),
        )
        .where(LeadQualification.is_current.is_(True), LeadQualification.icp_configuration_id == _ACTIVE_ICP)
        .subquery()
    )


def apply_status_filters(
    stmt: Select,
    *,
    research_status: str | None,
    opportunity_status: str | None,
    qualification: object,
    qualification_status: str | None,
    min_icp_score: float | None,
    max_icp_score: float | None,
) -> Select:
    if research_status:
        stmt = stmt.where(research_status_expr() == research_status)
    if opportunity_status:
        stmt = stmt.where(opportunity_status_expr() == opportunity_status)
    if qualification_status == "not_scored":
        stmt = stmt.where(qualification.c.q_status.is_(None))
    elif qualification_status:
        stmt = stmt.where(qualification.c.q_status == qualification_status)
    if min_icp_score is not None:
        stmt = stmt.where(qualification.c.q_score >= min_icp_score)
    if max_icp_score is not None:
        stmt = stmt.where(qualification.c.q_score <= max_icp_score)
    return stmt


def summaries(session: Session, company_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """Status columns for the given companies (one query)."""
    if not company_ids:
        return {}
    q = current_qualification()
    to_review = (
        select(func.count())
        .where(
            Opportunity.company_id == Company.id,
            Opportunity.is_active.is_(True),
            Opportunity.review_status.in_((ReviewStatus.PENDING_REVIEW, ReviewStatus.NEEDS_MORE_INFO)),
        )
        .scalar_subquery()
    )
    total = (
        select(func.count())
        .where(Opportunity.company_id == Company.id, Opportunity.is_active.is_(True))
        .scalar_subquery()
    )
    rows = session.execute(
        select(
            Company.id,
            research_status_expr(),
            opportunity_status_expr(),
            q.c.q_status,
            q.c.q_score,
            to_review,
            total,
        )
        .outerjoin(q, q.c.company_id == Company.id)
        .where(Company.id.in_(company_ids))
    ).all()
    return {
        r[0]: {
            "research_status": r[1],
            "opportunity_status": r[2],
            "qualification_status": str(r[3]) if r[3] is not None else None,
            "icp_score": r[4],
            "opportunities_to_review": r[5] or 0,
            "opportunities_total": r[6] or 0,
        }
        for r in rows
    }


def research_status_counts(session: Session) -> dict[str, int]:
    expr = research_status_expr().label("s")
    rows = session.execute(
        select(expr, func.count()).select_from(Company).where(Company.deleted_at.is_(None)).group_by(expr)
    ).all()
    return {s: n for s, n in rows}


__all__ = [
    "OPPORTUNITY_STATUSES",
    "RESEARCH_STATUSES",
    "apply_status_filters",
    "current_qualification",
    "research_status_counts",
    "summaries",
]


def facets(session: Session) -> dict:
    def distinct(column) -> list[str]:  # noqa: ANN001
        rows = session.scalars(
            select(column).where(Company.deleted_at.is_(None), column.is_not(None), column != "").distinct()
        ).all()
        return sorted({r.strip() for r in rows if r and r.strip()}, key=str.lower)

    return {
        "industries": distinct(Company.industry),
        "countries": distinct(Company.country),
        "cities": distinct(Company.city),
        "research_status_counts": research_status_counts(session),
    }
