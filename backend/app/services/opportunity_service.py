"""Opportunity discovery jobs and salesperson review.

A discovery job is a ResearchJob of kind "opportunity_discovery": it reads the company's latest AI
research, our product catalogue and the active ICP, asks the local model for hypotheses once, and
lets app.opportunities.rules check, de-duplicate and score them. Identical input reuses the earlier
result. A new run replaces only unreviewed opportunities; reviewed ones are never changed by AI.
"""

import logging
import uuid

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.ai.base import AIProvider, AIProviderError
from app.ai.opportunity_service import (
    FINDING_FIELDS,
    DiscoveryFailed,
    OpportunityDiscoveryAI,
    render_evidence,
    render_findings,
    render_products,
)
from app.ai.research_service import _attr
from app.core.config import Settings, get_settings
from app.db.base import utcnow
from app.models.company import Company
from app.models.enums import JobStatus, ProblemBasis, QualificationStatus, RejectionReason, ReviewStatus
from app.models.icp import ProductAndService
from app.models.jobs import ResearchJob
from app.models.research import CompanyResearch, LeadQualification, Opportunity
from app.opportunities import rules
from app.repositories.audit_repository import AuditRepository
from app.services.company_service import CompanyService
from app.services.errors import ConflictError, InvalidFieldError, NotFoundError
from app.services.qualification_service import QualificationService

logger = logging.getLogger(__name__)

KIND = "opportunity_discovery"
ACTIVE = (JobStatus.PENDING, JobStatus.RUNNING)
EDITABLE = (
    "opportunity_title",
    "business_problem",
    "problem_basis",
    "proposed_solution",
    "expected_business_outcome",
    "assumptions",
    "missing_information",
    "suggested_sales_questions",
)
_FINDING_KEYS = [key for key, _ in FINDING_FIELDS]


def _company_texts(company: Company, research: CompanyResearch) -> list[tuple[str, str]]:
    texts = [
        ("supplied industry", company.industry or ""),
        ("supplied description", company.company_description or ""),
        ("research: summary", research.research_summary or ""),
        ("research: business model", research.business_model or ""),
    ]
    for key in _FINDING_KEYS:
        value = getattr(research, key, None)
        if isinstance(value, list):
            texts.extend((f"research: {key.replace('_', ' ')}", str(v)) for v in value)
    texts.extend(
        ("evidence", f"{e.get('claim', '')} {e.get('supporting_excerpt', '')}")
        for e in research.evidence_references or []
    )
    return [t for t in texts if t[1]]


def _product_ref(product: ProductAndService) -> rules.ProductRef:
    return rules.ProductRef(
        label="",
        id=str(product.id),
        name=product.name,
        description=product.description or "",
        keywords=tuple(product.keywords or []),
        problems_solved=tuple(product.problems_solved or []),
        target_industries=tuple(product.target_industries or []),
        target_company_types=tuple(product.target_company_types or []),
        business_outcomes=tuple(product.business_outcomes or []),
        operational_challenges=tuple(product.operational_challenges or []),
        disqualifying_conditions=tuple(product.disqualifying_conditions or []),
    )


class OpportunityDiscoveryService:
    def __init__(self, session: Session, settings: Settings | None = None) -> None:
        self.session = session
        self.settings = settings or get_settings()
        self.audit = AuditRepository(session)

    # ---- inputs ------------------------------------------------------------------------------

    def _research(self, company_id: uuid.UUID) -> CompanyResearch | None:
        return self.session.scalars(
            select(CompanyResearch)
            .where(CompanyResearch.company_id == company_id)
            .order_by(CompanyResearch.created_at.desc())
        ).first()

    def _products(self) -> list[ProductAndService]:
        return list(
            self.session.scalars(
                select(ProductAndService)
                .where(ProductAndService.is_active.is_(True))
                .order_by(func.lower(ProductAndService.name))
            ).all()
        )

    def _qualification(self, company_id: uuid.UUID) -> LeadQualification | None:
        icp = QualificationService(self.session).active_icp()
        if icp is None:
            return None
        return self.session.scalars(
            select(LeadQualification).where(
                LeadQualification.company_id == company_id,
                LeadQualification.icp_configuration_id == icp.id,
                LeadQualification.is_current.is_(True),
            )
        ).first()

    # ---- starting ----------------------------------------------------------------------------

    def get_job(self, job_id: uuid.UUID) -> ResearchJob:
        job = self.session.scalars(
            select(ResearchJob)
            .options(selectinload(ResearchJob.company))
            .where(ResearchJob.id == job_id, ResearchJob.kind == KIND)
        ).first()
        if job is None:
            raise NotFoundError("Opportunity discovery job not found", job_id=job_id)
        return job

    def latest_job(self, company_id: uuid.UUID) -> ResearchJob | None:
        return self.session.scalars(
            select(ResearchJob)
            .options(selectinload(ResearchJob.company))
            .where(ResearchJob.company_id == company_id, ResearchJob.kind == KIND)
            .order_by(ResearchJob.created_at.desc())
        ).first()

    def start(self, company_id: uuid.UUID, *, actor: str, trigger: str = "manual") -> ResearchJob:
        company = CompanyService(self.session).get(company_id)
        active = self.session.scalars(
            select(ResearchJob).where(
                ResearchJob.company_id == company.id, ResearchJob.kind == KIND, ResearchJob.status.in_(ACTIVE)
            )
        ).first()
        if active:
            raise ConflictError(
                "Opportunity discovery is already running for this company.",
                reason="discovery_active",
                job_id=active.id,
            )
        if self._research(company.id) is None:
            raise ConflictError(
                "There is no AI research for this company yet. Run AI research first.", reason="no_research"
            )
        if not self._products():
            raise ConflictError(
                "No active products or services are configured. Add what we sell on the ICP settings page.",
                reason="no_products",
            )
        qualification = self._qualification(company.id)
        if qualification is not None and qualification.qualification_status == QualificationStatus.DISQUALIFIED:
            raise ConflictError(
                "This company is disqualified by the active ICP, so no opportunities are suggested.",
                reason="icp_disqualified",
            )
        job = ResearchJob(company_id=company.id, kind=KIND, trigger=trigger)
        self.session.add(job)
        self.session.flush()
        self.audit.record(
            actor=actor,
            action="opportunities.discovery_requested",
            entity_type="company",
            entity_id=str(company.id),
            details={"job_id": str(job.id), "trigger": trigger},
        )
        self.session.commit()
        return job

    def start_after_research(self, company_id: uuid.UUID) -> ResearchJob | None:
        if not self.settings.ai_auto_discover_opportunities:
            return None
        try:
            return self.start(company_id, actor="system", trigger="after_research")
        except ConflictError as exc:
            logger.info("opportunity discovery not started", extra={"reason": exc.extra.get("reason")})
            return None

    # ---- running (Celery worker, research queue) ---------------------------------------------

    def run(self, job_id: uuid.UUID, provider: AIProvider) -> ResearchJob:
        job = self.get_job(job_id)
        if job.status != JobStatus.PENDING:
            return job
        company = job.company
        job.status = JobStatus.RUNNING
        job.started_at = utcnow()
        self.session.commit()

        research = self._research(company.id)
        products = self._products()
        if research is None or not products:
            return self._finish(job, JobStatus.FAILED, "No AI research or no active products to match.")

        qualification = self._qualification(company.id)
        q_status = str(qualification.qualification_status) if qualification else None
        q_score = qualification.icp_score if qualification else None
        if q_status == QualificationStatus.DISQUALIFIED:
            return self._finish(job, JobStatus.FAILED, "The company is disqualified by the active ICP.")
        icp = QualificationService(self.session).active_icp()
        icp_challenges = ", ".join((icp.criteria or {}).get("challenges_solved", [])) if icp else ""

        texts = _company_texts(company, research)
        evidence = rules.build_evidence(research.evidence_references)
        shortlist = rules.shortlist_products([_product_ref(p) for p in products], texts)
        warnings: list[dict] = [{"type": "product_excluded", **e} for e in shortlist.excluded]
        ai = OpportunityDiscoveryAI(provider, self.settings)
        job.ai_provider, job.model_name, job.prompt_version = provider.name, provider.model, ai.prompt_version
        job.source_count = len(evidence)

        if not evidence:
            return self._finish(job, JobStatus.FAILED, "The research has no verified evidence to build on.", warnings)
        if not shortlist.products:
            warnings.append({"type": "no_fit", "detail": "Every product is excluded by its disqualifying conditions."})
            self._supersede(company.id)
            return self._finish(job, JobStatus.COMPLETED, None, warnings)

        qualification_text = (
            f"{q_status.replace('_', ' ')}" + (f", ICP score {q_score:.0f}/100" if q_score is not None else "")
            if q_status
            else "not scored"
        )
        values = {
            "company_name": _attr(company.company_name),
            "website": _attr(company.website or "unknown"),
            "supplied_facts": _attr(
                "; ".join(
                    f"{k}: {v}"
                    for k, v in (
                        ("industry", company.industry),
                        ("country", company.country),
                        ("employees", company.employee_range),
                    )
                    if v
                )
            )
            or "none",
            "qualification": qualification_text,
            "findings": render_findings(research.research_summary, {k: getattr(research, k) for k in _FINDING_KEYS}),
            "evidence": render_evidence(evidence),
            "products": render_products(shortlist.products),
            "icp_challenges": _attr(icp_challenges) or "none configured",
            "our_company": self._our_company(),
        }
        messages = ai.messages(**values)
        job.input_hash = rules.input_hash(
            prompt=ai.prompt_version,
            model=provider.model,
            messages=[m.content for m in messages],
            q=[q_status, q_score],
        )
        job.input_chars = sum(len(m.content) for m in messages)

        previous = self.session.scalars(
            select(ResearchJob).where(
                ResearchJob.company_id == company.id,
                ResearchJob.kind == KIND,
                ResearchJob.status == JobStatus.COMPLETED,
                ResearchJob.input_hash == job.input_hash,
                ResearchJob.id != job.id,
            )
        ).first()
        if previous is not None:
            job.reused_result = True
            return self._finish(job, JobStatus.COMPLETED, None, warnings)

        self.session.commit()
        try:
            result = ai.discover(messages)
        except DiscoveryFailed as exc:
            job.attempts, job.duration_ms = exc.attempts, exc.duration_ms
            job.prompt_tokens, job.completion_tokens = exc.prompt_tokens, exc.completion_tokens
            return self._finish(job, JobStatus.FAILED, str(exc), warnings)
        except AIProviderError as exc:
            return self._finish(job, JobStatus.FAILED, f"The AI model could not complete the request: {str(exc)[:300]}")

        job.attempts, job.duration_ms = result.attempts, result.duration_ms
        job.prompt_tokens, job.completion_tokens = result.prompt_tokens, result.completion_tokens
        job.model_name = result.model

        self._supersede(company.id)
        existing = [
            rules.Existing(
                product_id=str(o.product_and_service_id) if o.product_and_service_id else None,
                business_problem=o.business_problem or "",
                review_status=str(o.review_status),
            )
            for o in self.session.scalars(
                select(Opportunity).where(Opportunity.company_id == company.id, Opportunity.is_active.is_(True))
            ).all()
        ]
        assembly = rules.assemble(
            result.output.opportunities,
            evidence=evidence,
            shortlist=shortlist,
            company_texts=texts,
            qualification_status=q_status,
            qualification_score=q_score,
            existing=existing,
        )
        for candidate in assembly.candidates:
            self.session.add(self._opportunity(company.id, research.id, job.id, candidate))
        warnings += [{"type": "hypothesis_dropped", **d} for d in assembly.dropped]
        warnings += [{"type": "claim_removed", **c} for c in assembly.removed_claims]
        if not assembly.candidates:
            warnings.append(
                {"type": "no_fit", "detail": result.output.no_fit_reason or "The model found no supported opportunity."}
            )
        warnings.append({"type": "opportunities_created", "count": len(assembly.candidates)})
        return self._finish(job, JobStatus.COMPLETED, None, warnings)

    def _our_company(self) -> str:
        from app.models.user import OrganizationProfile

        profile = self.session.scalars(select(OrganizationProfile)).first()
        if profile is None:
            return "not described"
        parts = [
            profile.company_name,
            profile.description or "",
            f"Value proposition: {profile.value_proposition}" if profile.value_proposition else "",
            f"Markets: {profile.target_markets}" if profile.target_markets else "",
        ]
        return " ".join(" ".join(p.split()) for p in parts if p)[:1200]

    def _opportunity(
        self, company_id: uuid.UUID, research_id: uuid.UUID, job_id: uuid.UUID, c: rules.Candidate
    ) -> Opportunity:
        return Opportunity(
            company_id=company_id,
            company_research_id=research_id,
            product_and_service_id=uuid.UUID(c.product.id),
            discovery_job_id=job_id,
            product_name=c.product.name,
            opportunity_title=c.title[:255],
            business_problem=c.business_problem,
            problem_basis=c.problem_basis,
            evidence=[e.record() for e in c.evidence],
            supporting_source_urls=c.source_urls,
            proposed_solution=c.proposed_solution,
            expected_business_outcome=c.expected_business_outcome,
            assumptions=c.assumptions,
            missing_information=c.missing_information,
            suggested_sales_questions=c.suggested_sales_questions,
            confidence=c.scores["confidence"],
            confidence_score=c.scores["confidence_score"],
            priority=c.scores["priority"],
            priority_score=c.scores["priority_score"],
            score_details=c.scores["details"],
            dedup_key=c.dedup_key,
            ai_original=c.original,
            review_status=ReviewStatus.PENDING_REVIEW,
        )

    def _supersede(self, company_id: uuid.UUID) -> None:
        """Unreviewed, unedited suggestions from earlier runs are replaced by the new run."""
        self.session.execute(
            update(Opportunity)
            .where(
                Opportunity.company_id == company_id,
                Opportunity.is_active.is_(True),
                Opportunity.review_status == ReviewStatus.PENDING_REVIEW,
                Opportunity.edited_at.is_(None),
            )
            .values(is_active=False)
        )

    def fail(self, job_id: uuid.UUID, message: str) -> None:
        self.session.rollback()
        job = self.session.get(ResearchJob, job_id)
        if job is not None and job.status in ACTIVE:
            self._finish(job, JobStatus.FAILED, message)

    def _finish(
        self, job: ResearchJob, status: JobStatus, error: str | None, warnings: list[dict] | None = None
    ) -> ResearchJob:
        job.status = status
        job.error_message = error[:2000] if error else None
        if warnings is not None:
            job.warnings = warnings or None
        job.finished_at = utcnow()
        self.audit.record(
            actor="system",
            action=f"opportunities.discovery_{status.value}",
            entity_type="company",
            entity_id=str(job.company_id),
            details={"job_id": str(job.id), "reused": job.reused_result, "error": job.error_message},
        )
        self.session.commit()
        logger.info(
            "opportunity discovery finished",
            extra={"job_id": str(job.id), "status": status, "duration_ms": job.duration_ms},
        )
        return job


# ---- reading and reviewing ---------------------------------------------------------------------

_PRIORITY_RANK = case(
    (Opportunity.review_status == ReviewStatus.PENDING_REVIEW, 0),
    (Opportunity.review_status == ReviewStatus.NEEDS_MORE_INFO, 1),
    (Opportunity.review_status == ReviewStatus.ACCEPTED, 2),
    else_=3,
)
SORTS = {
    "priority": (_PRIORITY_RANK, Opportunity.priority_score.desc().nulls_last()),
    "-priority_score": (Opportunity.priority_score.desc().nulls_last(),),
    "-confidence_score": (Opportunity.confidence_score.desc().nulls_last(),),
    "-created_at": (Opportunity.created_at.desc(),),
    "company_name": (func.lower(Company.company_name),),
}


class OpportunityService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.audit = AuditRepository(session)

    def _visible(self):  # noqa: ANN202
        return (
            select(Opportunity)
            .join(Company, Company.id == Opportunity.company_id)
            .where(Opportunity.is_active.is_(True), Company.deleted_at.is_(None))
        )

    def get(self, opportunity_id: uuid.UUID) -> Opportunity:
        item = self.session.scalars(
            select(Opportunity).options(selectinload(Opportunity.company)).where(Opportunity.id == opportunity_id)
        ).first()
        if item is None:
            raise NotFoundError("Opportunity not found", opportunity_id=opportunity_id)
        return item

    def for_company(self, company_id: uuid.UUID) -> list[Opportunity]:
        CompanyService(self.session).get(company_id)
        return list(
            self.session.scalars(
                self._visible()
                .options(selectinload(Opportunity.company))
                .where(Opportunity.company_id == company_id)
                .order_by(*SORTS["priority"], Opportunity.id)
            ).all()
        )

    def table(
        self,
        *,
        review_status: ReviewStatus | None,
        priority: str | None,
        min_confidence: float | None,
        product_id: uuid.UUID | None,
        company_id: uuid.UUID | None,
        search: str | None,
        sort: str,
        limit: int,
        offset: int,
    ) -> tuple[list[Opportunity], int, dict[str, int]]:
        stmt = self._visible()
        if priority:
            stmt = stmt.where(Opportunity.priority == priority)
        if min_confidence is not None:
            stmt = stmt.where(Opportunity.confidence_score >= min_confidence)
        if product_id:
            stmt = stmt.where(Opportunity.product_and_service_id == product_id)
        if company_id:
            stmt = stmt.where(Opportunity.company_id == company_id)
        if search:
            like = f"%{search.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(Company.company_name).like(like),
                    func.lower(Opportunity.opportunity_title).like(like),
                    func.lower(Opportunity.product_name).like(like),
                )
            )
        sub = stmt.subquery()  # counts per review status ignore the status filter (for the chips)
        counts = {
            str(s): n
            for s, n in self.session.execute(
                select(sub.c.review_status, func.count()).group_by(sub.c.review_status)
            ).all()
        }
        if review_status:
            stmt = stmt.where(Opportunity.review_status == review_status)
        total = self.session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        items = self.session.scalars(
            stmt.options(selectinload(Opportunity.company))
            .order_by(*SORTS.get(sort, SORTS["priority"]), Opportunity.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return list(items), total, counts

    def edit(self, opportunity_id: uuid.UUID, changes: dict, *, actor: str) -> Opportunity:
        item = self.get(opportunity_id)
        changes = {k: v for k, v in changes.items() if k in EDITABLE}
        if not changes:
            return item
        if item.ai_original is None:
            item.ai_original = {}
        snapshot = dict(item.ai_original)
        snapshot.setdefault("_before_first_edit", {k: _plain(getattr(item, k)) for k in EDITABLE})
        item.ai_original = snapshot
        for key, value in changes.items():
            setattr(item, key, ProblemBasis(value) if key == "problem_basis" else value)
        if "problem_basis" in changes and item.evidence and item.score_details:
            # The basis is a scoring input: score again with the same fixed rules.
            scores = rules.rescore(item.evidence, ProblemBasis(changes["problem_basis"]), item.score_details)
            item.confidence, item.confidence_score = scores["confidence"], scores["confidence_score"]
            item.priority, item.priority_score = scores["priority"], scores["priority_score"]
            item.score_details = scores["details"]
        item.edited_by, item.edited_at = actor, utcnow()
        self.audit.record(
            actor=actor,
            action="opportunity.edited",
            entity_type="opportunity",
            entity_id=str(item.id),
            details={"fields": sorted(changes)},
        )
        self.session.commit()
        return item

    def review(
        self,
        opportunity_id: uuid.UUID,
        *,
        status: ReviewStatus,
        rejection_reason: RejectionReason | None,
        notes: str | None,
        actor: str,
    ) -> Opportunity:
        item = self.get(opportunity_id)
        if status == ReviewStatus.REJECTED and rejection_reason is None:
            raise InvalidFieldError("rejection_reason", "Choose why the opportunity is rejected.")
        if status == ReviewStatus.REJECTED and rejection_reason == RejectionReason.OTHER and not (notes or "").strip():
            raise InvalidFieldError("notes", 'Explain the rejection when the reason is "Other".')
        item.review_status = status
        item.rejection_reason = rejection_reason if status == ReviewStatus.REJECTED else None
        item.review_notes = (notes or "").strip() or None
        if status == ReviewStatus.PENDING_REVIEW:
            item.reviewed_by = item.reviewed_at = None
        else:
            item.reviewed_by, item.reviewed_at = actor, utcnow()
        self.audit.record(
            actor=actor,
            action=f"opportunity.{status.value}",
            entity_type="opportunity",
            entity_id=str(item.id),
            details={"rejection_reason": item.rejection_reason, "notes": item.review_notes},
        )
        self.session.commit()
        return item


def _plain(value: object) -> object:
    return value.value if isinstance(value, ProblemBasis) else value
