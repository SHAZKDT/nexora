"""The salesperson dashboard: real counts from the database only (nothing is estimated)."""

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.db.session import get_db
from app.models.audit import AuditLog
from app.models.company import Company
from app.models.enums import CrawlJobStatus, JobStatus, ReviewStatus
from app.models.imports import ImportJob
from app.models.jobs import CrawlJob, ResearchJob
from app.models.research import Opportunity
from app.services import company_overview as overview
from app.services.qualification_service import QualificationService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

DbSession = Annotated[Session, Depends(get_db)]
FAILURE_WINDOW_DAYS = 30


def _unresolved_failures(db: Session) -> list[dict]:
    """Failed jobs from the last 30 days with no later successful job of the same kind for the company
    (the latest failure per company and step)."""
    since = utcnow() - timedelta(days=FAILURE_WINDOW_DAYS)
    failures: list[dict] = []
    crawl_failed = db.execute(
        select(CrawlJob.id, CrawlJob.company_id, CrawlJob.finished_at, CrawlJob.error_message, Company.company_name)
        .join(Company, Company.id == CrawlJob.company_id)
        .where(CrawlJob.status == CrawlJobStatus.FAILED, CrawlJob.created_at >= since, Company.deleted_at.is_(None))
    ).all()
    for job_id, company_id, finished, error, name in crawl_failed:
        later = db.scalar(
            select(func.count())
            .select_from(CrawlJob)
            .where(
                CrawlJob.company_id == company_id,
                CrawlJob.status.in_((CrawlJobStatus.COMPLETED, CrawlJobStatus.PARTIAL)),
                CrawlJob.created_at > select(CrawlJob.created_at).where(CrawlJob.id == job_id).scalar_subquery(),
            )
        )
        if not later:
            failures.append(
                {
                    "kind": "crawl",
                    "job_id": job_id,
                    "company_id": company_id,
                    "company_name": name,
                    "finished_at": finished,
                    "error": error,
                }
            )
    ai_failed = db.execute(
        select(
            ResearchJob.id,
            ResearchJob.kind,
            ResearchJob.company_id,
            ResearchJob.finished_at,
            ResearchJob.error_message,
            ResearchJob.created_at,
            Company.company_name,
        )
        .join(Company, Company.id == ResearchJob.company_id)
        .where(ResearchJob.status == JobStatus.FAILED, ResearchJob.created_at >= since, Company.deleted_at.is_(None))
    ).all()
    for job_id, kind, company_id, finished, error, created, name in ai_failed:
        later = db.scalar(
            select(func.count())
            .select_from(ResearchJob)
            .where(
                ResearchJob.company_id == company_id,
                ResearchJob.kind == kind,
                ResearchJob.status == JobStatus.COMPLETED,
                ResearchJob.created_at > created,
            )
        )
        if not later:
            failures.append(
                {
                    "kind": "ai_research" if kind == "company_research" else "discovery",
                    "job_id": job_id,
                    "company_id": company_id,
                    "company_name": name,
                    "finished_at": finished,
                    "error": error,
                }
            )
    failures.sort(key=lambda f: f["finished_at"] or utcnow(), reverse=True)
    # One entry per company and step: the most recent failure.
    latest: dict[tuple, dict] = {}
    for failure in failures:
        latest.setdefault((failure["company_id"], failure["kind"]), failure)
    return list(latest.values())


def queue_status(db: Session) -> dict:
    active = (JobStatus.PENDING, JobStatus.RUNNING)
    crawl = dict(
        db.execute(
            select(CrawlJob.status, func.count())
            .where(CrawlJob.status.in_((CrawlJobStatus.PENDING, CrawlJobStatus.RUNNING)))
            .group_by(CrawlJob.status)
        ).all()
    )
    ai = db.execute(
        select(ResearchJob.kind, ResearchJob.status, func.count())
        .where(ResearchJob.status.in_(active))
        .group_by(ResearchJob.kind, ResearchJob.status)
    ).all()

    def ai_count(kind: str, status: JobStatus) -> int:
        return sum(n for k, s, n in ai if k == kind and s == status)

    return {
        "crawl": {"pending": crawl.get(CrawlJobStatus.PENDING, 0), "running": crawl.get(CrawlJobStatus.RUNNING, 0)},
        "ai_research": {
            "pending": ai_count("company_research", JobStatus.PENDING),
            "running": ai_count("company_research", JobStatus.RUNNING),
        },
        "discovery": {
            "pending": ai_count("opportunity_discovery", JobStatus.PENDING),
            "running": ai_count("opportunity_discovery", JobStatus.RUNNING),
        },
    }


@router.get("/summary")
def summary(db: DbSession) -> dict:
    research = overview.research_status_counts(db)
    total = sum(research.values())
    qualification = QualificationService(db)
    icp = qualification.active_icp()
    q_counts = qualification.status_counts() if icp else {}
    opp = dict(
        db.execute(
            select(Opportunity.review_status, func.count())
            .join(Company, Company.id == Opportunity.company_id)
            .where(Opportunity.is_active.is_(True), Company.deleted_at.is_(None))
            .group_by(Opportunity.review_status)
        ).all()
    )
    # Work done in the app; sign-in events are left out (they are in the audit log for administrators).
    activity = db.scalars(
        select(AuditLog)
        .where(~AuditLog.action.startswith("auth."), ~AuditLog.action.startswith("user."))
        .order_by(AuditLog.occurred_at.desc(), AuditLog.id)
        .limit(20)
    ).all()
    failures = _unresolved_failures(db)
    return {
        "companies": {
            "total": total,
            "researched": research.get("researched", 0),
            "awaiting_research": research.get("not_started", 0) + research.get("crawled", 0),
            "in_progress": research.get("in_progress", 0),
            "failed": research.get("failed", 0),
        },
        "qualification": {
            "icp": {"name": icp.name, "version": icp.version} if icp else None,
            "strong_fit": q_counts.get("strong_fit", 0),
            "potential_fit": q_counts.get("potential_fit", 0),
            "needs_review": q_counts.get("needs_review", 0),
        },
        "opportunities": {
            "total": sum(opp.values()),
            "to_review": opp.get(ReviewStatus.PENDING_REVIEW, 0) + opp.get(ReviewStatus.NEEDS_MORE_INFO, 0),
            "accepted": opp.get(ReviewStatus.ACCEPTED, 0),
            "rejected": opp.get(ReviewStatus.REJECTED, 0),
        },
        "imports": {"total": db.scalar(select(func.count()).select_from(ImportJob)) or 0},
        "queue": queue_status(db),
        "failed_jobs": {"count": len(failures), "window_days": FAILURE_WINDOW_DAYS, "items": failures[:10]},
        "recent_activity": [
            {
                "occurred_at": a.occurred_at,
                "actor": a.actor,
                "action": a.action,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "details": a.details,
            }
            for a in activity
        ],
    }


@router.get("/failed-jobs")
def failed_jobs(db: DbSession) -> dict:
    """Unresolved failures (last 30 days) with the company, for the jobs page."""
    items = _unresolved_failures(db)
    return {"items": items, "window_days": FAILURE_WINDOW_DAYS}


@router.get("/queue")
def queue(db: DbSession) -> dict:
    return queue_status(db)
