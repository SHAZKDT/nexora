"""Deterministic lead qualification: an ICP version + a company's facts -> score, status, explanation.

Pure Python, no AI and no randomness: the same inputs always give the same result, and the input
hash records exactly what the result was computed from. AI took part earlier only, when it turned
the company's website into research findings (with verified evidence); here those findings are
matched against the ICP with plain rules.

Principles:
- Hard disqualification (excluded industries, disqualification rules) is decided first and kept
  separate from the score: a disqualified company still shows its score, but its status says why.
- Missing information is never negative. A category with no data is "unknown": it is left out of the
  weighted average and listed as missing. When too little of the weight is known (coverage below
  the ICP's minimum) the result is "needs review" instead of a low score.
- Identity facts (industry, size, location) that are known but do not match score 0. Website
  signals (product relevance, operational need, growth, technology) only add evidence: finding none
  means "unknown", not "bad".
"""

import hashlib
import json
from dataclasses import asdict, dataclass, field

from app.models.enums import QualificationStatus
from app.qualification.criteria import CATEGORIES, ICPCriteria
from app.qualification.normalize import (
    TermMatch,
    country_code,
    country_name,
    find_terms,
    parse_range,
    ranges_overlap,
    region_countries,
)

ENGINE_VERSION = "qualification-engine/1"

LABELS = {
    "industry_fit": "Industry fit",
    "company_size_fit": "Company size fit",
    "geographic_fit": "Geographic fit",
    "product_relevance": "Product relevance",
    "operational_need": "Operational need",
    "growth_signals": "Growth signals",
    "technology_fit": "Technology fit",
    "evidence_quality": "Evidence quality",
}
POSITIVE_POINTS, POSITIVE_CAP = 3.0, 9.0
NEGATIVE_POINTS, NEGATIVE_CAP = 5.0, 15.0


# ---- inputs -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class CompanyFacts:
    """Values supplied by the sales team or imported files (never AI-generated)."""

    company_name: str
    industry: str | None = None
    country: str | None = None
    city: str | None = None
    employee_range: str | None = None
    revenue_range: str | None = None
    description: str | None = None


@dataclass(frozen=True)
class ResearchFacts:
    """The latest AI research result for the company (Phase 5), as stored."""

    research_id: str
    summary: str = ""
    business_model: str = ""
    lists: dict[str, list[str]] = field(default_factory=dict)
    evidence: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class ProductFacts:
    """One of our own products or services."""

    name: str
    keywords: tuple[str, ...] = ()
    problems_solved: tuple[str, ...] = ()
    target_industries: tuple[str, ...] = ()


# ---- outputs ----------------------------------------------------------------------------------


@dataclass
class CategoryResult:
    category: str
    label: str
    weight: float
    status: str  # "scored" | "unknown" | "not_configured"
    score: float | None  # 0..1 when scored
    explanation: str
    evidence: list[dict] = field(default_factory=list)

    @property
    def configured(self) -> bool:
        return self.status != "not_configured" and self.weight > 0


@dataclass
class QualificationOutcome:
    status: QualificationStatus
    score: float | None  # 0..100
    coverage: float  # share of configured weight with known data
    categories: list[CategoryResult]
    disqualifications: list[dict]
    adjustments: list[dict]
    positive_signals: list[str]
    negative_signals: list[str]
    missing_information: list[str]
    explanation: str
    input_hash: str
    engine_version: str = ENGINE_VERSION

    def breakdown(self) -> list[dict]:
        return [asdict(c) for c in self.categories]


# ---- helpers ----------------------------------------------------------------------------------


def _sentence(parts: list[str]) -> str:
    """Join notes and capitalise only the first letter (str.capitalize would lowercase names)."""
    text = "; ".join(parts)
    return text[:1].upper() + text[1:]


def _ev(matches: list[TermMatch]) -> list[dict]:
    return [{"term": m.term, "source": m.source, "text": m.text} for m in matches]


def _joined(values: list[str] | None) -> str:
    return "; ".join(values or [])


class _Texts:
    """Labelled text snippets the rules search in."""

    def __init__(self, company: CompanyFacts, research: ResearchFacts | None) -> None:
        self.company = company
        self.research = research
        lists = research.lists if research else {}
        self.r = {name: _joined(lists.get(name)) for name in lists}

    def supplied(self, *names: str) -> list[tuple[str, str]]:
        values = {"industry": self.company.industry, "description": self.company.description}
        return [(f"supplied {n}", values[n] or "") for n in names]

    def research_fields(self, *names: str) -> list[tuple[str, str]]:
        if not self.research:
            return []
        out = []
        for name in names:
            if name == "summary":
                out.append(("research: company overview", self.research.summary))
            elif name == "business_model":
                out.append(("research: business model", self.research.business_model))
            else:
                out.append((f"research: {name.replace('_', ' ')}", self.r.get(name, "")))
        return out


def _research_countries(research: ResearchFacts | None) -> set[str]:
    codes: set[str] = set()
    for location in (research.lists.get("locations") if research else None) or []:
        for part in [location, *location.replace("(", ",").replace(")", ",").split(",")]:
            code = country_code(part)
            if code:
                codes.add(code)
    return codes


def _company_country(company: CompanyFacts) -> str | None:
    return country_code(company.country)


# ---- categories -------------------------------------------------------------------------------


def _industry(icp: ICPCriteria, t: _Texts, weight: float) -> CategoryResult:
    label = LABELS["industry_fit"]
    if not icp.target_industries:
        return CategoryResult("industry_fit", label, weight, "not_configured", None, "No target industries configured")
    supplied = find_terms(icp.target_industries, t.supplied("industry"))
    if supplied:
        return CategoryResult(
            "industry_fit",
            label,
            weight,
            "scored",
            1.0,
            f'Supplied industry matches target "{supplied[0].term}"',
            _ev(supplied),
        )
    researched = find_terms(
        icp.target_industries, t.research_fields("industries_served", "summary", "products_and_services")
    )
    if researched and t.company.industry:
        # The supplied industry is known and does not match; the website mentions a target industry
        # (often a customer industry). Count it, but less than an unconflicted match.
        return CategoryResult(
            "industry_fit",
            label,
            weight,
            "scored",
            0.5,
            f"Supplied industry ({t.company.industry}) is not a target, but the website mentions "
            f'target industry "{researched[0].term}"',
            _ev(researched),
        )
    if researched:
        return CategoryResult(
            "industry_fit",
            label,
            weight,
            "scored",
            0.8,
            f'Website research matches target industry "{researched[0].term}"',
            _ev(researched),
        )
    known = t.company.industry or (t.research and t.research.lists.get("industries_served"))
    if known:
        shown = t.company.industry or _joined(t.research.lists.get("industries_served"))[:120]
        return CategoryResult(
            "industry_fit", label, weight, "scored", 0.0, f"Industry is known ({shown}) but is not a target industry"
        )
    return CategoryResult("industry_fit", label, weight, "unknown", None, "Industry is unknown")


def _size(icp: ICPCriteria, company: CompanyFacts, weight: float) -> CategoryResult:
    label = LABELS["company_size_fit"]
    if not icp.preferred_company_sizes and not icp.revenue_ranges:
        return CategoryResult(
            "company_size_fit", label, weight, "not_configured", None, "No size or revenue preferences configured"
        )
    parts, notes, evidence = [], [], []
    for kind, configured, value in (
        ("employees", icp.preferred_company_sizes, company.employee_range),
        ("revenue", icp.revenue_ranges, company.revenue_range),
    ):
        if not configured:
            continue
        actual = parse_range(value)
        if actual is None:
            notes.append(f"{kind} unknown")
            continue
        hit = next((r for r in configured if (p := parse_range(r)) and ranges_overlap(actual, p)), None)
        parts.append(1.0 if hit else 0.0)
        notes.append(f"{kind} {value} {'within preferred ' + hit if hit else 'outside preferred ranges'}")
        evidence.append({"term": hit or ", ".join(configured), "source": f"supplied {kind}", "text": value})
    if not parts:
        return CategoryResult(
            "company_size_fit",
            label,
            weight,
            "unknown",
            None,
            "Company size and revenue are unknown (the website research never estimates them)",
        )
    return CategoryResult(
        "company_size_fit", label, weight, "scored", sum(parts) / len(parts), _sentence(notes), evidence
    )


def _geography(icp: ICPCriteria, t: _Texts, weight: float) -> CategoryResult:
    label = LABELS["geographic_fit"]
    if not icp.target_countries and not icp.target_regions:
        return CategoryResult(
            "geographic_fit", label, weight, "not_configured", None, "No target countries or regions configured"
        )
    targets: dict[str, str] = {}
    for country in icp.target_countries:
        if code := country_code(country):
            targets[code] = country
    for region in icp.target_regions:
        for code in region_countries(region) or ():
            targets.setdefault(code, region)
    supplied = _company_country(t.company)
    if supplied:
        name = country_name(supplied)
        if supplied in targets:
            return CategoryResult(
                "geographic_fit",
                label,
                weight,
                "scored",
                1.0,
                f'Based in {name}, within target "{targets[supplied]}"',
                [{"term": targets[supplied], "source": "supplied country", "text": t.company.country}],
            )
        return CategoryResult(
            "geographic_fit", label, weight, "scored", 0.0, f"Based in {name}, outside the target countries and regions"
        )
    found = _research_countries(t.research)
    if found:
        hits = sorted(c for c in found if c in targets)
        if hits:
            return CategoryResult(
                "geographic_fit",
                label,
                weight,
                "scored",
                0.7,
                f"Website mentions presence in {', '.join(country_name(c) for c in hits)} (target)",
                [{"term": targets[c], "source": "research: locations", "text": country_name(c)} for c in hits],
            )
        return CategoryResult(
            "geographic_fit",
            label,
            weight,
            "scored",
            0.2,
            "Website mentions locations, none in the target countries or regions",
        )
    return CategoryResult("geographic_fit", label, weight, "unknown", None, "Country is unknown")


def _signal_score(matches: int, one: float) -> float:
    return 1.0 if matches >= 2 else one


def _products(icp: ICPCriteria, t: _Texts, products: list[ProductFacts], weight: float) -> CategoryResult:
    label = LABELS["product_relevance"]
    if not products and not icp.preferred_business_models:
        return CategoryResult(
            "product_relevance", label, weight, "not_configured", None, "No products or business models configured"
        )
    texts = [
        *t.supplied("industry", "description"),
        *t.research_fields(
            "products_and_services",
            "industries_served",
            "operational_signals",
            "potential_challenges",
            "summary",
            "business_model",
        ),
    ]
    parts, notes, evidence = [], [], []
    best: tuple[int, str, list[TermMatch]] = (0, "", [])
    for product in products:
        matches = find_terms([*product.keywords, *product.problems_solved, *product.target_industries], texts)
        if len(matches) > best[0]:
            best = (len(matches), product.name, matches)
    if best[0]:
        parts.append(_signal_score(best[0], 0.6))
        notes.append(f'{best[0]} match(es) for our offering "{best[1]}"')
        evidence += _ev(best[2])
    models = find_terms(
        icp.preferred_business_models, t.research_fields("business_model", "summary") + t.supplied("description")
    )
    if models:
        parts.append(1.0)
        notes.append(f'business model matches "{models[0].term}"')
        evidence += _ev(models)
    if not parts:
        return CategoryResult(
            "product_relevance",
            label,
            weight,
            "unknown",
            None,
            "No evidence yet that our products or preferred business models fit",
        )
    return CategoryResult("product_relevance", label, weight, "scored", max(parts), _sentence(notes), evidence)


def _operations(icp: ICPCriteria, t: _Texts, weight: float) -> CategoryResult:
    label = LABELS["operational_need"]
    terms = [*icp.operational_characteristics, *icp.business_challenges]
    if not terms:
        return CategoryResult(
            "operational_need",
            label,
            weight,
            "not_configured",
            None,
            "No operational characteristics or challenges configured",
        )
    matches = find_terms(
        terms,
        [
            *t.research_fields(
                "operational_signals",
                "potential_challenges",
                "digital_transformation_signals",
                "products_and_services",
                "summary",
                "business_model",
            ),
            *t.supplied("description"),
        ],
    )
    if not matches:
        return CategoryResult(
            "operational_need",
            label,
            weight,
            "unknown",
            None,
            "No evidence found of the operations or challenges we address",
        )
    return CategoryResult(
        "operational_need",
        label,
        weight,
        "scored",
        _signal_score(len(matches), 0.6),
        f"Matches: {', '.join(m.term for m in matches[:5])}",
        _ev(matches),
    )


def _growth(t: _Texts, weight: float) -> CategoryResult:
    label = LABELS["growth_signals"]
    if weight <= 0:
        return CategoryResult("growth_signals", label, weight, "not_configured", None, "Weight is zero")
    if not t.research:
        return CategoryResult("growth_signals", label, weight, "unknown", None, "No website research yet")
    parts = {"growth": 0.4, "expansion": 0.3, "hiring": 0.3}
    score, found, evidence = 0.0, [], []
    for kind, share in parts.items():
        items = t.research.lists.get(f"{kind}_signals") or []
        if items:
            score += share
            found.append(kind)
            evidence.append({"term": kind, "source": f"research: {kind} signals", "text": items[0][:200]})
    if not found:
        return CategoryResult(
            "growth_signals", label, weight, "unknown", None, "No growth, expansion or hiring signals found"
        )
    return CategoryResult(
        "growth_signals", label, weight, "scored", round(score, 4), f"Signals found: {', '.join(found)}", evidence
    )


def _technology(icp: ICPCriteria, t: _Texts, weight: float) -> CategoryResult:
    label = LABELS["technology_fit"]
    if not icp.target_technologies:
        return CategoryResult(
            "technology_fit", label, weight, "not_configured", None, "No target technologies configured"
        )
    matches = find_terms(
        icp.target_technologies,
        [
            *t.research_fields("technologies", "digital_transformation_signals"),
            *t.supplied("description"),
        ],
    )
    if not matches:
        return CategoryResult("technology_fit", label, weight, "unknown", None, "No target technologies mentioned")
    return CategoryResult(
        "technology_fit",
        label,
        weight,
        "scored",
        _signal_score(len(matches), 0.7),
        f"Mentions {', '.join(m.term for m in matches[:5])}",
        _ev(matches),
    )


def _evidence(t: _Texts, weight: float) -> CategoryResult:
    label = LABELS["evidence_quality"]
    if weight <= 0:
        return CategoryResult("evidence_quality", label, weight, "not_configured", None, "Weight is zero")
    if not t.research:
        return CategoryResult("evidence_quality", label, weight, "unknown", None, "No website research yet")
    items = t.research.evidence
    if not items:
        return CategoryResult("evidence_quality", label, weight, "scored", 0.0, "The research has no evidence")
    support = sum(
        1.0 if e.get("verification") == "verified" else 0.5 if e.get("verification") == "partial" else 0.0
        for e in items
    )
    score = support / len(items) * min(1.0, len(items) / 6)
    verified = sum(e.get("verification") == "verified" for e in items)
    return CategoryResult(
        "evidence_quality",
        label,
        weight,
        "scored",
        round(score, 4),
        f"{verified} of {len(items)} evidence excerpts verified on the website",
    )


# ---- disqualification and signals -------------------------------------------------------------


def _disqualifications(icp: ICPCriteria, t: _Texts) -> list[dict]:
    reasons: list[dict] = []
    industry_texts = t.supplied("industry") + t.research_fields("industries_served")
    for match in find_terms(icp.excluded_industries, industry_texts):
        reasons.append(
            {
                "rule": "excluded industry",
                "reason": f'Excluded industry "{match.term}"',
                "matched": match.text,
                "source": match.source,
            }
        )
    supplied_country = _company_country(t.company)
    for rule in icp.disqualification_rules:
        hit: tuple[str, str] | None = None
        if rule.field == "industry":
            m = find_terms(rule.values, industry_texts)
            hit = (m[0].source, m[0].text) if m else None
        elif rule.field == "any_text":
            texts = t.supplied("industry", "description") + t.research_fields(
                "summary", "business_model", "products_and_services", "industries_served", "operational_signals"
            )
            m = find_terms(rule.values, texts)
            hit = (m[0].source, m[0].text) if m else None
        elif rule.field == "country" and supplied_country:
            if supplied_country in {country_code(v) for v in rule.values}:
                hit = ("supplied country", t.company.country or "")
        elif rule.field == "region" and supplied_country:
            if any(supplied_country in (region_countries(v) or ()) for v in rule.values):
                hit = ("supplied country", t.company.country or "")
        elif rule.field in ("employee_range", "revenue_range"):
            value = t.company.employee_range if rule.field == "employee_range" else t.company.revenue_range
            actual = parse_range(value)
            if actual and any((r := parse_range(v)) and ranges_overlap(actual, r) for v in rule.values):
                hit = (f"supplied {rule.field.replace('_', ' ')}", value or "")
        if hit:  # rules never fire on missing data
            reasons.append(
                {
                    "rule": f"{rule.field}: {', '.join(rule.values)}",
                    "reason": rule.reason,
                    "matched": hit[1][:200],
                    "source": hit[0],
                }
            )
    return reasons


def _all_texts(t: _Texts) -> list[tuple[str, str]]:
    names = ("summary", "business_model", *(t.research.lists.keys() if t.research else ()))
    return t.supplied("industry", "description") + t.research_fields(*dict.fromkeys(names))


# ---- main -------------------------------------------------------------------------------------


def input_hash(
    icp_id: str,
    icp_version: int,
    icp: ICPCriteria,
    company: CompanyFacts,
    research: ResearchFacts | None,
    products: list[ProductFacts],
) -> str:
    payload = {
        "engine": ENGINE_VERSION,
        "icp": [icp_id, icp_version, icp.model_dump(mode="json")],
        "company": asdict(company),
        "research": asdict(research) if research else None,
        # Order-independent: the catalogue's listing order must not change the hash.
        "products": sorted(json.dumps(asdict(p), sort_keys=True) for p in products),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def qualify(
    *,
    icp_id: str,
    icp_name: str,
    icp_version: int,
    icp: ICPCriteria,
    company: CompanyFacts,
    research: ResearchFacts | None,
    products: list[ProductFacts],
) -> QualificationOutcome:
    t = _Texts(company, research)
    w = icp.weights
    categories = [
        _industry(icp, t, w.industry_fit),
        _size(icp, company, w.company_size_fit),
        _geography(icp, t, w.geographic_fit),
        _products(icp, t, products, w.product_relevance),
        _operations(icp, t, w.operational_need),
        _growth(t, w.growth_signals),
        _technology(icp, t, w.technology_fit),
        _evidence(t, w.evidence_quality),
    ]
    assert [c.category for c in categories] == list(CATEGORIES)

    configured = [c for c in categories if c.configured]
    scored = [c for c in configured if c.status == "scored"]
    total_weight = sum(c.weight for c in configured)
    known_weight = sum(c.weight for c in scored)
    coverage = round(known_weight / total_weight, 4) if total_weight else 0.0

    positives = find_terms(icp.positive_signals, _all_texts(t))
    negatives = find_terms(icp.negative_signals, _all_texts(t))
    adjustments = [
        {"type": "positive", "term": m.term, "source": m.source, "points": POSITIVE_POINTS} for m in positives
    ]
    adjustments += [
        {"type": "negative", "term": m.term, "source": m.source, "points": -NEGATIVE_POINTS} for m in negatives
    ]
    bonus = min(POSITIVE_CAP, POSITIVE_POINTS * len(positives)) - min(NEGATIVE_CAP, NEGATIVE_POINTS * len(negatives))

    score: float | None = None
    if scored:
        base = sum(c.weight * (c.score or 0.0) for c in scored) / known_weight * 100
        score = round(min(100.0, max(0.0, base + bonus)), 1)

    disqualifications = _disqualifications(icp, t)
    thresholds = icp.thresholds
    if disqualifications:
        status = QualificationStatus.DISQUALIFIED
    elif score is None or coverage < thresholds.min_coverage:
        status = QualificationStatus.NEEDS_REVIEW
    elif score >= thresholds.strong_fit:
        status = QualificationStatus.STRONG_FIT
    elif score >= thresholds.potential_fit:
        status = QualificationStatus.POTENTIAL_FIT
    else:
        status = QualificationStatus.WEAK_FIT

    missing = [f"{c.label}: {c.explanation}" for c in configured if c.status == "unknown"]
    positive_signals = [f"{c.label}: {c.explanation}" for c in scored if (c.score or 0) >= 0.6]
    positive_signals += [f'Positive signal "{m.term}" ({m.source})' for m in positives]
    negative_signals = [f"{c.label}: {c.explanation}" for c in scored if (c.score or 0) < 0.3]
    negative_signals += [f'Negative signal "{m.term}" ({m.source})' for m in negatives]

    explanation = _explain(
        status,
        score,
        coverage,
        icp_name,
        icp_version,
        categories,
        disqualifications,
        adjustments,
        thresholds.min_coverage,
    )
    return QualificationOutcome(
        status=status,
        score=score,
        coverage=coverage,
        categories=categories,
        disqualifications=disqualifications,
        adjustments=adjustments,
        positive_signals=positive_signals,
        negative_signals=negative_signals,
        missing_information=missing,
        explanation=explanation,
        input_hash=input_hash(icp_id, icp_version, icp, company, research, products),
    )


_STATUS_TEXT = {
    QualificationStatus.STRONG_FIT: "Strong fit",
    QualificationStatus.POTENTIAL_FIT: "Potential fit",
    QualificationStatus.WEAK_FIT: "Weak fit",
    QualificationStatus.DISQUALIFIED: "Disqualified",
    QualificationStatus.NEEDS_REVIEW: "Needs review",
}


def _explain(
    status, score, coverage, icp_name, icp_version, categories, disqualifications, adjustments, min_coverage
) -> str:  # noqa: ANN001, PLR0913
    lines = [
        f'{_STATUS_TEXT[status]} against ICP "{icp_name}" version {icp_version}: '
        + (f"score {score:.0f}/100" if score is not None else "no score")
        + f", based on {coverage:.0%} of the scoring weight (the rest is unknown)."
    ]
    if disqualifications:
        lines.append(
            "Disqualified by: "
            + "; ".join(f'{d["reason"]} (found in {d["source"]}: "{d["matched"][:80]}")' for d in disqualifications)
            + "."
        )
    elif status == QualificationStatus.NEEDS_REVIEW:
        lines.append(
            f"Too little is known to score reliably (minimum {min_coverage:.0%} of the weight); "
            "missing information is not counted against the company."
        )
    for c in categories:
        if c.status == "scored":
            lines.append(f"- {c.label} ({c.score:.0%}, weight {c.weight:g}): {c.explanation}.")
    unknown = [c.label for c in categories if c.status == "unknown" and c.configured]
    if unknown:
        lines.append("Unknown, not scored: " + ", ".join(unknown) + ".")
    for a in adjustments:
        lines.append(
            f'{"+" if a["points"] > 0 else ""}{a["points"]:g} points: {a["type"]} signal "{a["term"]}" ({a["source"]}).'
        )
    return "\n".join(lines)
