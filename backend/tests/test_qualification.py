"""ICP configuration and deterministic lead qualification."""

import uuid

import pytest
from sqlalchemy import func, select

from app.models import Company, CompanyResearch, LeadQualification
from app.qualification.criteria import ICPCriteria
from app.qualification.engine import CompanyFacts, ProductFacts, ResearchFacts, qualify
from app.qualification.normalize import country_code, find_terms, parse_range, region_countries
from app.services.errors import InvalidFieldError
from app.services.qualification_service import QualificationService, validate_criteria

# ---- helpers -----------------------------------------------------------------------------------


def icp(**overrides: object) -> ICPCriteria:
    base = {
        "target_industries": ["logistics", "food production"],
        "target_countries": [],
        "target_regions": ["DACH"],
        "preferred_company_sizes": ["51-200", "201-500"],
        "operational_characteristics": ["warehouse", "fleet"],
        "business_challenges": ["driver shortage"],
        "target_technologies": ["SAP"],
    }
    base.update(overrides)
    return ICPCriteria.model_validate(base)


ROUTE_PLANNER = ProductFacts(
    name="Route Planner", keywords=("route planning", "fleet"), problems_solved=("driver shortage",)
)

RESEARCH = ResearchFacts(
    research_id="r1",
    summary="Acme Freight runs refrigerated trucking and cold-chain warehouses.",
    business_model="B2B logistics services for food producers.",
    lists={
        "industries_served": ["Food production", "Retail"],
        "products_and_services": ["Refrigerated trucking", "Warehousing"],
        "locations": ["Hamburg, Germany", "Gdansk, Poland"],
        "operational_signals": ["Operates a fleet of 120 trucks", "Runs 3 cold-chain warehouses"],
        "potential_challenges": ["May face driver shortages"],
        "growth_signals": ["New depot opened in 2026"],
        "hiring_signals": ["Hiring 12 drivers"],
        "expansion_signals": [],
        "technologies": ["SAP S/4HANA"],
        "digital_transformation_signals": [],
    },
    evidence=[{"verification": "verified"}] * 5 + [{"verification": "partial"}],
)


def run(
    criteria: ICPCriteria | None = None,
    company: CompanyFacts | None = None,
    research=RESEARCH,
    products=None,
    version=1,
):  # noqa: ANN001
    return qualify(
        icp_id="icp-1",
        icp_name="Default",
        icp_version=version,
        icp=criteria or icp(),
        company=company
        or CompanyFacts("Acme Freight", industry="Logistics", country="Germany", employee_range="51-200"),
        research=research,
        products=[ROUTE_PLANNER] if products is None else products,
    )


def category(outcome, name: str):  # noqa: ANN001
    return next(c for c in outcome.categories if c.category == name)


# ---- normalization -----------------------------------------------------------------------------


def test_term_matching_is_whole_word_and_plural_tolerant() -> None:
    texts = [("a", "Cold-chain Warehouses and LOGISTIC services"), ("b", "astrologistic nonsense")]
    found = {m.term: m.source for m in find_terms(["warehouse", "logistics", "fleet", "cold chain"], texts)}
    assert found == {"warehouse": "a", "logistics": "a", "cold chain": "a"}
    assert find_terms(["SAP"], [("t", "Uses SAP S/4HANA")])[0].term == "SAP"
    assert find_terms(["SAP"], [("t", "sapphire")]) == []


@pytest.mark.parametrize(
    ("value", "code"),
    [
        ("Germany", "DE"),
        ("DE", "DE"),
        ("deu", "DE"),
        ("UK", "GB"),
        ("United Kingdom", "GB"),
        ("USA", "US"),
        ("Deutschland", "DE"),
        ("Türkiye", "TR"),
        ("Turkey", "TR"),
        ("UAE", "AE"),
        ("Atlantis", None),
        ("", None),
    ],
)
def test_country_codes(value: str, code: str | None) -> None:
    assert country_code(value) == code


def test_regions() -> None:
    assert region_countries("DACH") == {"DE", "AT", "CH"}
    assert "SE" in region_countries("nordics") and "GB" in region_countries("Europe")
    assert region_countries("Narnia") is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("51-200", (51, 200)),
        ("201–500", (201, 500)),
        ("1,000+", (1000, float("inf"))),
        ("10k-50k", (10_000, 50_000)),
        ("$10M - $50M", (10e6, 50e6)),
        ("10-50M", (10e6, 50e6)),
        ("<50", (0, 50)),
        ("up to 10", (0, 10)),
        ("250", (250, 250)),
        ("1.5bn+", (1.5e9, float("inf"))),
        ("unknown", None),
        ("", None),
    ],
)
def test_parse_range(text: str, expected: tuple | None) -> None:
    assert parse_range(text) == expected


# ---- criteria ----------------------------------------------------------------------------------


def test_criteria_clean_and_validate() -> None:
    criteria = ICPCriteria.model_validate(
        {"target_industries": "Logistics, logistics ,  Food  production,", "weights": {"industry_fit": 40}}
    )
    assert criteria.target_industries == ["Logistics", "Food production"]
    assert criteria.weights.industry_fit == 40 and criteria.weights.company_size_fit == 10
    with pytest.raises(ValueError):
        ICPCriteria.model_validate(
            {
                "weights": {
                    k: 0
                    for k in (
                        "industry_fit",
                        "company_size_fit",
                        "geographic_fit",
                        "product_relevance",
                        "operational_need",
                        "growth_signals",
                        "technology_fit",
                        "evidence_quality",
                    )
                }
            }
        )
    with pytest.raises(ValueError):
        ICPCriteria.model_validate({"thresholds": {"strong_fit": 40, "potential_fit": 60}})
    with pytest.raises(ValueError):
        ICPCriteria.model_validate({"disqualification_rules": [{"field": "industry", "values": [], "reason": "x"}]})


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"target_countries": ["Germany", "Atlantis"]}, "target_countries"),
        ({"target_regions": ["Narnia"]}, "target_regions"),
        ({"preferred_company_sizes": ["medium-ish"]}, "preferred_company_sizes"),
        (
            {"disqualification_rules": [{"field": "country", "values": ["Mordor"], "reason": "x"}]},
            "disqualification_rules[0]",
        ),
    ],
)
def test_unusable_values_are_rejected(overrides: dict, field: str) -> None:
    with pytest.raises(InvalidFieldError) as exc:
        validate_criteria(icp(**overrides))
    assert exc.value.extra["field"] == field


# ---- categories --------------------------------------------------------------------------------


def test_strong_fit_with_full_explanation() -> None:
    outcome = run()
    assert outcome.status == "strong_fit" and outcome.score >= 75 and outcome.coverage == 1.0
    assert category(outcome, "industry_fit").score == 1.0
    assert category(outcome, "company_size_fit").score == 1.0
    assert category(outcome, "geographic_fit").score == 1.0
    product = category(outcome, "product_relevance")
    assert product.score == 1.0 and "Route Planner" in product.explanation
    assert category(outcome, "technology_fit").score == 0.7
    assert category(outcome, "growth_signals").score == 0.7
    assert category(outcome, "evidence_quality").score == pytest.approx(11 / 12, rel=1e-3)
    assert outcome.explanation.startswith('Strong fit against ICP "Default" version 1')
    assert "- Industry fit (100%, weight 20): Supplied industry matches target" in outcome.explanation


def test_research_only_and_known_mismatches() -> None:
    research_only = run(company=CompanyFacts("Acme Freight"))
    assert category(research_only, "industry_fit").score == 0.8
    assert category(research_only, "geographic_fit").score == 0.7  # Hamburg, Germany via research
    assert category(research_only, "company_size_fit").status == "unknown"

    mismatch = run(
        company=CompanyFacts("Acme", industry="Banking", country="France", employee_range="5000+"), research=None
    )
    assert category(mismatch, "industry_fit").score == 0.0
    assert category(mismatch, "geographic_fit").score == 0.0
    assert category(mismatch, "company_size_fit").score == 0.0
    # Everything known is a mismatch (score 0), but only 45% of the weight is known: needs review.
    assert mismatch.score == 0.0 and mismatch.coverage == 0.45 and mismatch.status == "needs_review"
    with_research = run(
        company=CompanyFacts("Acme", industry="Banking", country="France", employee_range="5000+"),
        criteria=icp(target_industries=["insurance"]),
    )
    assert with_research.coverage == 1.0
    assert [category(with_research, c).score for c in ("industry_fit", "company_size_fit", "geographic_fit")] == [
        0,
        0,
        0,
    ]

    conflict = run(company=CompanyFacts("Acme", industry="Banking"))  # website mentions serving food producers
    industry = category(conflict, "industry_fit")
    assert industry.score == 0.5 and "Supplied industry (Banking) is not a target" in industry.explanation


def test_missing_information_is_not_negative() -> None:
    company = CompanyFacts("Acme Freight", industry="Logistics", country="Austria")
    outcome = run(company=company, research=None, products=[])
    scored = [c.category for c in outcome.categories if c.status == "scored"]
    assert scored == ["industry_fit", "geographic_fit"]
    assert outcome.score == 100.0  # the unknowns did not drag the score down
    assert outcome.status == "needs_review"  # but too little is known to call it a strong fit
    assert outcome.coverage < 0.5
    assert any(m.startswith("Company size fit") for m in outcome.missing_information)
    assert "missing information is not counted against the company" in outcome.explanation
    no_signals = run(
        research=ResearchFacts("r2", summary="We bake bread."), company=CompanyFacts("Bakery", industry="Logistics")
    )
    assert category(no_signals, "operational_need").status == "unknown"  # absence of evidence is not evidence


def test_hard_disqualification_is_separate_from_the_score() -> None:
    criteria = icp(
        excluded_industries=["retail"],
        disqualification_rules=[{"field": "country", "values": ["Poland"], "reason": "No sales team in Poland"}],
    )
    outcome = run(criteria)
    assert outcome.status == "disqualified" and outcome.score >= 75  # high score, still disqualified
    assert outcome.disqualifications[0]["reason"] == 'Excluded industry "retail"'
    assert outcome.disqualifications[0]["source"] == "research: industries served"
    assert len(outcome.disqualifications) == 1  # country rule needs a supplied country of Poland

    polish = run(criteria, company=CompanyFacts("Acme", industry="Logistics", country="PL"))
    assert {d["reason"] for d in polish.disqualifications} == {'Excluded industry "retail"', "No sales team in Poland"}

    size_rule = icp(disqualification_rules=[{"field": "employee_range", "values": ["1-10"], "reason": "Too small"}])
    assert run(size_rule, company=CompanyFacts("Tiny", employee_range="2-5")).status == "disqualified"
    assert run(size_rule, company=CompanyFacts("Unknown size")).status != "disqualified"  # never on missing data


def test_thresholds_and_signal_adjustments() -> None:
    criteria = icp(positive_signals=["new depot", "cold chain"], negative_signals=["insolvency"])
    outcome = run(criteria)
    assert [a["points"] for a in outcome.adjustments] == [3.0, 3.0]
    plain = run()
    assert outcome.score == min(100.0, plain.score + 6)
    neg = run(icp(negative_signals=["refrigerated"]))
    assert neg.adjustments == [
        {"type": "negative", "term": "refrigerated", "source": "research: company overview", "points": -5.0}
    ]
    weak = run(icp(thresholds={"strong_fit": 100, "potential_fit": 100}))
    assert weak.status == "weak_fit"


def test_scoring_is_reproducible() -> None:
    first, second = run(), run()
    assert first.input_hash == second.input_hash and first.score == second.score
    assert first.breakdown() == second.breakdown() and first.explanation == second.explanation
    other_product = ProductFacts(name="Telematics", keywords=("telematics",))
    assert (
        run(products=[ROUTE_PLANNER, other_product]).input_hash
        == run(products=[other_product, ROUTE_PLANNER]).input_hash
    )
    assert run(version=2).input_hash != first.input_hash
    assert (
        run(
            company=CompanyFacts("Acme Freight", industry="Logistics", country="Germany", employee_range="201-500")
        ).input_hash
        != first.input_hash
    )


# ---- service (database) ------------------------------------------------------------------------


@pytest.fixture
def acme(db_session) -> Company:
    company = Company(
        company_name="Acme Freight",
        normalized_name="acme freight",
        industry="Logistics",
        country="Germany",
        employee_range="51-200",
        website="https://acme.com",
        primary_domain="acme.com",
    )
    db_session.add(company)
    db_session.flush()
    db_session.add(
        CompanyResearch(
            company_id=company.id,
            research_summary=RESEARCH.summary,
            business_model=RESEARCH.business_model,
            evidence_references=[{"claim": "x", "verification": "verified"}] * 6,
            **RESEARCH.lists,
        )
    )
    db_session.commit()
    return company


def test_versions_activation_and_recalculation(db_session, acme) -> None:
    service = QualificationService(db_session)
    v1 = service.create_icp(
        name="Default", criteria=icp(), description=None, change_note="first", activate=True, actor="admin"
    )
    assert (v1.version, v1.is_active) == (1, True)
    result = service.recalculate_all()
    assert result == {"evaluated": 1, "changed": 1, "unchanged": 0}
    assert service.recalculate_all() == {"evaluated": 1, "changed": 0, "unchanged": 1}  # same inputs, same result

    v2 = service.create_icp(
        name="Default",
        criteria=icp(target_regions=["Nordics"]),
        description=None,
        change_note="Nordics only",
        activate=True,
        actor="admin",
    )
    db_session.refresh(v1)
    assert (v2.version, v2.is_active, v1.is_active) == (2, True, False)
    service.recalculate_all()
    rows = db_session.scalars(select(LeadQualification).order_by(LeadQualification.created_at)).all()
    assert [(r.icp_version, r.is_current) for r in rows] == [(1, False), (2, True)]
    assert next(c for c in rows[1].score_breakdown if c["category"] == "geographic_fit")["score"] == 0.0

    service.activate_icp(v1.id, actor="admin")  # roll back
    service.recalculate_all()
    current = db_session.scalars(select(LeadQualification).where(LeadQualification.is_current.is_(True))).one()
    assert current.icp_version == 1 and current.input_hash == rows[0].input_hash  # identical to the original v1 result
    assert db_session.get(type(v1), v1.id).criteria == icp().model_dump(mode="json")  # versions never change


def test_changed_company_data_gives_a_new_current_result(db_session, acme) -> None:
    service = QualificationService(db_session)
    service.create_icp(name="Default", criteria=icp(), description=None, change_note=None, activate=True, actor="a")
    first = service.qualify_one(acme.id)
    acme.employee_range = "5000+"
    db_session.commit()
    second = service.qualify_one(acme.id)
    assert second.id != first.id and second.icp_score < first.icp_score
    db_session.refresh(first)
    assert not first.is_current and second.is_current


# ---- API ---------------------------------------------------------------------------------------


def criteria_payload(**overrides: object) -> dict:
    return icp(**overrides).model_dump(mode="json")


def test_icp_api(client, queued_qualification) -> None:
    assert client.get("/api/icp/active").status_code == 404
    bad = client.post("/api/icp", json={"criteria": criteria_payload(target_regions=["Narnia"])})
    assert bad.status_code == 422 and bad.json()["detail"]["field"] == "target_regions"

    first = client.post("/api/icp", json={"criteria": criteria_payload(), "change_note": "initial"})
    assert first.status_code == 201 and first.json()["version"] == 1 and first.json()["is_active"]
    draft = client.post(
        "/api/icp", json={"criteria": criteria_payload(target_regions=["Nordics"]), "activate": False}
    ).json()
    assert draft["version"] == 2 and not draft["is_active"]
    assert client.get("/api/icp/active").json()["version"] == 1
    assert queued_qualification == ["all"]  # only the activated version triggered recalculation

    assert client.post(f"/api/icp/{draft['id']}/activate").json()["is_active"]
    assert client.post(f"/api/icp/{draft['id']}/activate").status_code == 409
    assert [v["version"] for v in client.get("/api/icp").json()] == [2, 1]
    assert queued_qualification == ["all", "all"]


def test_products_api(client, queued_qualification) -> None:
    created = client.post("/api/products", json={"name": "Route Planner", "keywords": "route planning, fleet, fleet"})
    assert created.status_code == 201 and created.json()["keywords"] == ["route planning", "fleet"]
    assert client.post("/api/products", json={"name": "route planner"}).status_code == 409
    pid = created.json()["id"]
    assert client.patch(f"/api/products/{pid}", json={"is_active": False}).json()["is_active"] is False
    assert client.delete(f"/api/products/{pid}").status_code == 204
    assert client.get("/api/products").json() == []
    assert queued_qualification == ["all", "all", "all"]


def test_qualification_table_and_company_view(client, db_session, acme) -> None:
    service = QualificationService(db_session)
    assert client.get("/api/qualifications").json()["icp"] is None
    assert client.post(f"/api/companies/{acme.id}/qualify").status_code == 409  # no ICP yet

    service.create_icp(name="Default", criteria=icp(), description=None, change_note=None, activate=True, actor="a")
    other = Company(company_name="Zeta Bank", normalized_name="zeta bank", industry="Banking", country="France")
    db_session.add(other)
    db_session.commit()
    service.recalculate_all()

    table = client.get("/api/qualifications").json()
    assert [r["company"]["company_name"] for r in table["items"]] == ["Acme Freight", "Zeta Bank"]  # best score first
    assert table["items"][0]["qualification_status"] == "strong_fit" and table["status_counts"]["strong_fit"] == 1
    assert len(table["items"][0]["score_breakdown"]) == 8
    low_coverage = Company(
        company_name="Aardvark Logistics", normalized_name="aardvark logistics", industry="Logistics"
    )
    db_session.add(low_coverage)
    db_session.commit()
    service.recalculate_all()  # industry only: score 100 but needs review
    best = [r["company"]["company_name"] for r in client.get("/api/qualifications").json()["items"]]
    assert best[0] == "Acme Freight" and best.index("Aardvark Logistics") > 0  # real fit ranks above a thin 100
    highest = client.get("/api/qualifications", params={"sort": "-icp_score"}).json()["items"]
    assert highest[0]["company"]["company_name"] == "Aardvark Logistics"
    by_name = client.get("/api/qualifications", params={"sort": "company_name"}).json()
    assert [r["company"]["company_name"] for r in by_name["items"]] == [
        "Aardvark Logistics",
        "Acme Freight",
        "Zeta Bank",
    ]
    assert client.get("/api/qualifications", params={"status": "strong_fit"}).json()["total"] == 1
    acme_score = table["items"][0]["icp_score"]
    assert client.get("/api/qualifications", params={"min_score": acme_score, "search": "acme"}).json()["total"] == 1
    assert (
        client.get("/api/qualifications", params={"min_score": acme_score + 0.1, "search": "acme"}).json()["total"] == 0
    )
    assert client.get("/api/qualifications", params={"search": "zeta"}).json()["total"] == 1

    view = client.get(f"/api/companies/{acme.id}/qualification").json()
    assert view["current"]["explanation"].startswith("Strong fit") and len(view["history"]) == 1
    again = client.post(f"/api/companies/{acme.id}/qualify").json()
    assert again["id"] == view["current"]["id"]  # nothing changed: same result kept
    assert db_session.scalar(select(func.count()).select_from(LeadQualification)) == 3
    assert client.get(f"/api/companies/{uuid.uuid4()}/qualification").status_code == 404
