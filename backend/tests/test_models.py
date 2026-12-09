"""Schema-level tests: relationships, foreign keys, cascades and constraints."""

import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.db.base import utcnow
from app.models import (
    AuditLog,
    Company,
    CompanyResearch,
    CompanyWebsite,
    Contact,
    CrawlJob,
    ICPConfiguration,
    ImportJob,
    LeadQualification,
    Opportunity,
    ProductAndService,
    ResearchJob,
    SourceDocument,
    UploadedFile,
    User,
)


def company(name: str = "Acme", domain: str | None = "acme.com", **kw) -> Company:
    return Company(company_name=name, normalized_name=name.lower(), primary_domain=domain, **kw)


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def build_graph(session) -> tuple[Company, User]:
    """One of every entity, wired together the way the pipeline will use them."""
    user = User(email="rep@example.com", full_name="Sales Rep")
    acme = company()
    session.add_all([user, acme])
    session.flush()

    site = CompanyWebsite(
        company=acme, website_url="https://acme.com", domain="acme.com", website_type="primary", source="manual"
    )
    upload = UploadedFile(
        original_filename="leads.xlsx",
        stored_path="2026/12/abc.xlsx",
        size_bytes=1024,
        sha256="a" * 64,
        uploaded_by_id=user.id,
    )
    session.add_all([site, upload])
    session.flush()
    session.add(
        ImportJob(
            uploaded_file_id=upload.id,
            file_format="xlsx",
            created_by_id=user.id,
            total_rows=10,
            column_mapping={"company_name": "Company"},
        )
    )

    research_job = ResearchJob(company_id=acme.id, requested_by_id=user.id)
    session.add(research_job)
    session.flush()
    crawl = CrawlJob(
        company_id=acme.id, research_job_id=research_job.id, company_website_id=site.id, start_url=site.website_url
    )
    session.add(crawl)
    session.flush()
    doc = SourceDocument(
        company_id=acme.id,
        crawl_job_id=crawl.id,
        source_url="https://acme.com/about",
        source_type="website_page",
        page_title="About",
        extracted_text="We ship chilled goods.",
        content_hash="b" * 64,
        fetched_at=utcnow(),
        crawl_status="fetched",
        evidence_metadata={"char_count": 22},
    )
    session.add(doc)
    session.flush()
    research = CompanyResearch(
        company_id=acme.id,
        research_job_id=research_job.id,
        industries_served=[{"value": "Cold chain", "kind": "fact", "evidence": [{"source_document_id": str(doc.id)}]}],
        research_confidence="high",
        model_name="qwen3:8b",
    )
    icp = ICPConfiguration(
        name="Default", version=1, is_active=True, criteria={"industries": {"weight": 30}}, created_by_id=user.id
    )
    product = ProductAndService(name="Route Optimizer", keywords=["routing", "fleet"])
    session.add_all([research, icp, product])
    session.flush()
    session.add_all(
        [
            LeadQualification(
                company_id=acme.id,
                icp_configuration_id=icp.id,
                company_research_id=research.id,
                icp_score=72.5,
                icp_version=1,
            ),
            Opportunity(
                company_id=acme.id,
                company_research_id=research.id,
                product_and_service_id=product.id,
                opportunity_title="Fleet routing",
                reviewed_by_id=user.id,
            ),
            Contact(company_id=acme.id, full_name="Jane Doe", source="website", source_document_id=doc.id),
            AuditLog(actor="rep@example.com", actor_user_id=user.id, action="test", entity_type="company"),
        ]
    )
    session.commit()
    return acme, user


def test_full_graph_and_defaults(db_session) -> None:
    acme, _ = build_graph(db_session)
    db_session.refresh(acme)
    assert [w.domain for w in acme.websites] == ["acme.com"]
    assert len(acme.source_documents) == len(acme.research) == len(acme.qualifications) == 1
    opp = acme.opportunities[0]
    # AI output is a hypothesis until reviewed.
    assert (opp.review_status, opp.confidence, opp.priority) == ("pending_review", "unknown", "medium")
    assert acme.qualifications[0].qualification_status == "needs_review"
    assert acme.company_status == "active" and acme.duplicate_status == "none"
    assert db_session.scalars(select(ImportJob)).one().status == "awaiting_confirmation"


def test_deleting_a_company_row_cascades_to_its_data(db_session) -> None:
    acme, _ = build_graph(db_session)
    db_session.delete(acme)
    db_session.commit()
    for model in (
        CompanyWebsite,
        SourceDocument,
        CompanyResearch,
        LeadQualification,
        Opportunity,
        Contact,
        ResearchJob,
        CrawlJob,
    ):
        assert count(db_session, model) == 0, model.__name__
    # Shared data is unaffected.
    assert count(db_session, ICPConfiguration) == count(db_session, ProductAndService) == count(db_session, User) == 1


def test_deleting_a_user_keeps_records_and_clears_links(db_session) -> None:
    _, user = build_graph(db_session)
    db_session.delete(user)
    db_session.commit()
    db_session.expire_all()
    assert db_session.scalars(select(Opportunity)).one().reviewed_by_id is None
    assert db_session.scalars(select(AuditLog)).one().actor_user_id is None
    assert db_session.scalars(select(UploadedFile)).one().uploaded_by_id is None


def test_active_domain_must_be_unique_but_deleted_ones_do_not_count(db_session) -> None:
    db_session.add(company("Old", deleted_at=utcnow()))
    db_session.add(company("New"))
    db_session.commit()
    db_session.add(company("Clash"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_company_website_domain_unique_per_company(db_session) -> None:
    acme = company()
    acme.websites = [
        CompanyWebsite(website_url="https://acme.com", domain="acme.com", source="manual"),
        CompanyWebsite(website_url="https://www.acme.com/x", domain="acme.com", source="manual"),
    ]
    db_session.add(acme)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


@pytest.mark.parametrize(
    "make",
    [
        pytest.param(lambda cid: LeadQualification(company_id=cid, icp_score=150), id="icp_score_over_100"),
        pytest.param(lambda cid: LeadQualification(company_id=cid, icp_score=-1), id="icp_score_negative"),
        pytest.param(
            lambda cid: Contact(company_id=cid, full_name="X", source="website"), id="website_contact_without_source"
        ),
        pytest.param(lambda cid: Opportunity(company_id=uuid.uuid4(), opportunity_title="x"), id="unknown_company_fk"),
    ],
)
def test_constraints_reject_bad_rows(db_session, make) -> None:
    acme = company()
    db_session.add(acme)
    db_session.commit()
    db_session.add(make(acme.id))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_only_one_active_icp_and_versions_are_unique(db_session) -> None:
    db_session.add_all(
        [
            ICPConfiguration(name="Default", version=1, is_active=False, criteria={}),
            ICPConfiguration(name="Default", version=2, is_active=True, criteria={}),
        ]
    )
    db_session.commit()
    db_session.add(ICPConfiguration(name="Other", version=1, is_active=True, criteria={}))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
    db_session.add(ICPConfiguration(name="Default", version=2, criteria={}))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_user_email_unique(db_session) -> None:
    db_session.add_all([User(email="a@example.com", full_name="A"), User(email="a@example.com", full_name="B")])
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()
