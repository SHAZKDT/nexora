"""Deterministic opportunity rules: everything except understanding text happens here.

The model proposes hypotheses that cite evidence ids ("E3") and product ids ("P1"). This module:

- builds the numbered evidence and product lists the model sees;
- leaves out products whose disqualifying conditions apply to the company;
- checks every hypothesis: a product we sell, at least one valid citation, a problem basis no
  stronger than its evidence, and no claims about budgets, timelines, buying intent,
  decision-makers or customer relationships (questions about them are allowed);
- de-duplicates within a run and against opportunities that already exist;
- computes confidence and priority (the model's own confidence is only one input).

Pure functions: the same inputs always give the same result.
"""

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field

from app.ai.schemas import OpportunityHypothesis
from app.models.enums import ConfidenceLevel, Priority, ProblemBasis
from app.qualification.normalize import find_terms, normalize_text

MAX_EVIDENCE = 30
MAX_PRODUCTS = 8
SIMILAR = 0.5  # word overlap (Jaccard) above which two problems for one product are the same

# ---- inputs ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class EvidenceRef:
    label: str  # "E1"
    claim: str
    source_url: str
    source_document_id: str | None
    excerpt: str
    evidence_type: str  # direct_fact | inference
    verification: str  # verified | partial

    def record(self) -> dict:
        return {
            "evidence_id": self.label,
            "claim": self.claim,
            "source_url": self.source_url,
            "source_document_id": self.source_document_id,
            "supporting_excerpt": self.excerpt,
            "evidence_type": self.evidence_type,
            "verification": self.verification,
        }


@dataclass(frozen=True)
class ProductRef:
    label: str  # "P1"
    id: str
    name: str
    description: str = ""
    keywords: tuple[str, ...] = ()
    problems_solved: tuple[str, ...] = ()
    target_industries: tuple[str, ...] = ()
    target_company_types: tuple[str, ...] = ()
    business_outcomes: tuple[str, ...] = ()
    operational_challenges: tuple[str, ...] = ()
    disqualifying_conditions: tuple[str, ...] = ()

    @property
    def match_terms(self) -> list[str]:
        return [
            *self.keywords,
            *self.problems_solved,
            *self.operational_challenges,
            *self.target_industries,
            *self.target_company_types,
        ]


@dataclass
class ProductShortlist:
    products: list[ProductRef]  # relabelled P1..Pn, best keyword match first
    term_matches: dict[str, list[str]]  # product id -> matched terms
    excluded: list[dict] = field(default_factory=list)  # {"product", "reason"}


def build_evidence(evidence_references: list[dict] | None) -> list[EvidenceRef]:
    """Research evidence the model may cite: only excerpts found (or mostly found) in the page."""
    refs: list[EvidenceRef] = []
    seen: set[str] = set()
    ordered = sorted(
        evidence_references or [],
        key=lambda e: (e.get("verification") != "verified", e.get("evidence_type") != "direct_fact"),
    )
    for item in ordered:
        if item.get("verification") not in {"verified", "partial"}:
            continue
        key = normalize_text(item.get("supporting_excerpt", ""))
        if not key or key in seen:
            continue
        seen.add(key)
        refs.append(
            EvidenceRef(
                label=f"E{len(refs) + 1}",
                claim=str(item.get("claim", ""))[:400],
                source_url=str(item.get("source_url", "")),
                source_document_id=item.get("source_document_id"),
                excerpt=str(item.get("supporting_excerpt", ""))[:600],
                evidence_type=str(item.get("evidence_type", "inference")),
                verification=str(item["verification"]),
            )
        )
        if len(refs) >= MAX_EVIDENCE:
            break
    return refs


def shortlist_products(products: list[ProductRef], company_texts: list[tuple[str, str]]) -> ProductShortlist:
    """Leave out products whose disqualifying conditions are found; rank the rest by keyword match.

    Products without any keyword match stay in (the model may see a fit keywords miss), but they
    rank lower and score lower. At most MAX_PRODUCTS are sent to the model.
    """
    ranked: list[tuple[int, str, ProductRef, list[str]]] = []
    excluded: list[dict] = []
    for product in products:
        blocked = find_terms(list(product.disqualifying_conditions), company_texts)
        if blocked:
            excluded.append(
                {
                    "product": product.name,
                    "reason": f'Disqualifying condition "{blocked[0].term}" found in {blocked[0].source}',
                }
            )
            continue
        matched = [m.term for m in find_terms(product.match_terms, company_texts)]
        ranked.append((-len(matched), product.name.lower(), product, matched))
    ranked.sort(key=lambda r: (r[0], r[1]))
    for _, _, product, _ in ranked[MAX_PRODUCTS:]:
        excluded.append({"product": product.name, "reason": "Weaker keyword match than the products sent"})
    chosen = ranked[:MAX_PRODUCTS]
    relabelled = [ProductRef(**{**asdict(p), "label": f"P{i}"}) for i, (_, _, p, _) in enumerate(chosen, start=1)]
    return ProductShortlist(
        products=relabelled,
        term_matches={p.id: matched for _, _, p, matched in chosen},
        excluded=excluded,
    )


# ---- claims we must not make ------------------------------------------------------------------

# Statements (not questions) asserting things we cannot know from a website.
_FORBIDDEN = {
    "budget": re.compile(r"\bbudget(s|ed|ing)?\b|\b(has|have|with) (the )?funds? (for|to)\b", re.I),
    "buying_intent": re.compile(
        r"\b(plans?|planning|intends?|intending|looking|wants?|ready|seeking|eager|keen|about) to "
        r"(buy|purchase|procure|invest in|acquire|adopt|switch)\b|\b(buying|purchase|purchasing) intent\b"
        r"|\bactively (looking|searching|evaluating|seeking)\b|\bin the market for\b",
        re.I,
    ),
    "timeline": re.compile(
        r"\b(within|in the next|over the next|by|before|this|next) "
        r"(\d+ )?(q[1-4]|days?|weeks?|months?|quarters?|years?|fiscal year|end of (the )?year)\b"
        r"|\b(purchase|buying|decision|procurement) (timeline|timeframe|window)\b|\bin (q[1-4]|20\d\d)\b",
        re.I,
    ),
    "decision_maker": re.compile(
        r"\bdecision[- ]makers?\b|\b(ceo|cto|cio|coo|cfo|cmo|head of (it|procurement|operations|purchasing))\b"
        r"|\b(procurement|purchasing) (team|manager|lead)\b|\bsigns? off\b",
        re.I,
    ),
    # A relationship with US; "retaining existing customers" is a normal business problem.
    "customer_relationship": re.compile(
        r"\b(existing|current|former|past) (customer|client|partner)s? of (ours|us|our company)\b"
        r"|\balready (uses?|using|works? with|buys? from|licenses?) (us|our)\b|\b(customer|client|partner) of ours\b"
        r"|\b(works?|worked|partners?|partnered) with us\b|\bour (existing|current) (customer|client)\b",
        re.I,
    ),
}
_CERTAINTY = re.compile(r"\b(definitely|certainly|clearly|undoubtedly|obviously|surely)\s+", re.I)
_SENTENCES = re.compile(r"(?<=[.!?])\s+")


def forbidden_claims(text: str) -> list[str]:
    return [name for name, pattern in _FORBIDDEN.items() if pattern.search(text)]


def _clean_text(text: str, removed: list[dict], field_name: str) -> str:
    """Drop sentences that make forbidden claims; remove words of certainty."""
    kept = []
    for sentence in _SENTENCES.split(text.strip()):
        kinds = forbidden_claims(sentence)
        if kinds:
            removed.append({"field": field_name, "text": sentence[:300], "kinds": kinds})
        elif sentence:
            kept.append(_CERTAINTY.sub("", sentence))
    return " ".join(kept).strip()


def _clean_list(items: list[str], removed: list[dict], field_name: str) -> list[str]:
    out = []
    for item in items:
        kinds = forbidden_claims(item)
        if kinds:
            removed.append({"field": field_name, "text": item[:300], "kinds": kinds})
        else:
            out.append(_CERTAINTY.sub("", item))
    return out


# ---- scoring ------------------------------------------------------------------------------------

_VERIFICATION_WEIGHT = {"verified": 1.0, "partial": 0.6}
_BASIS_WEIGHT = {ProblemBasis.VERIFIED_FACT: 1.0, ProblemBasis.INFERENCE: 0.75, ProblemBasis.HYPOTHESIS: 0.5}
# Confidence cannot be high unless the website states the problem: inference at most medium,
# hypothesis at most low.
_BASIS_CAP = {ProblemBasis.VERIFIED_FACT: 1.0, ProblemBasis.INFERENCE: 0.69, ProblemBasis.HYPOTHESIS: 0.44}
# Qualification statuses as an ICP-fit factor; unknown (needs review / not scored) is neutral.
_ICP_FIT = {"strong_fit": 1.0, "potential_fit": 0.75, "weak_fit": 0.35, "needs_review": 0.5}


def confidence_band(score: float) -> ConfidenceLevel:
    if score >= 0.7:
        return ConfidenceLevel.HIGH
    if score >= 0.45:
        return ConfidenceLevel.MEDIUM
    return ConfidenceLevel.LOW


def priority_band(score: float) -> Priority:
    if score >= 70:
        return Priority.HIGH
    if score >= 45:
        return Priority.MEDIUM
    return Priority.LOW


def score(
    *,
    cited: list[EvidenceRef],
    basis: ProblemBasis,
    product_terms_matched: int,
    model_confidence: float,
    qualification_status: str | None,
    qualification_score: float | None,
) -> dict:
    """Confidence (0-1) and priority (0-100) with the components that produced them."""
    evidence = sum(_VERIFICATION_WEIGHT.get(e.verification, 0.2) for e in cited) / len(cited)
    evidence *= min(1.0, 0.6 + 0.2 * len(cited))  # one citation 0.8, two or more 1.0
    product = 1.0 if product_terms_matched >= 2 else 0.7 if product_terms_matched == 1 else 0.4
    raw = 0.35 * evidence + 0.25 * _BASIS_WEIGHT[basis] + 0.2 * product + 0.2 * max(0.0, min(1.0, model_confidence))
    confidence = round(min(raw, _BASIS_CAP[basis]), 3)
    if qualification_status in {"strong_fit", "potential_fit", "weak_fit"} and qualification_score is not None:
        icp = 0.5 * _ICP_FIT[qualification_status] + 0.5 * qualification_score / 100
    else:
        icp = _ICP_FIT.get(qualification_status or "", 0.5)
    priority = round(100 * (0.6 * confidence + 0.4 * icp), 1)
    return {
        "confidence_score": confidence,
        "confidence": confidence_band(confidence),
        "priority_score": priority,
        "priority": priority_band(priority),
        "details": {
            "evidence_strength": round(evidence, 3),
            "uncapped_confidence": round(raw, 3),
            "basis_cap": _BASIS_CAP[basis],
            "problem_basis": basis.value,
            "product_match": product,
            "product_terms_matched": product_terms_matched,
            "model_confidence": round(model_confidence, 3),
            "icp_fit": round(icp, 3),
            "icp_status": qualification_status,
            "icp_score": qualification_score,
            "formula": "confidence = 0.35 evidence + 0.25 basis + 0.2 product match + 0.2 model, capped by the "
            "problem basis (inference 0.69, hypothesis 0.44); priority = 100 x (0.6 confidence + 0.4 ICP fit)",
        },
    }


def rescore(evidence_records: list[dict], basis: ProblemBasis, details: dict) -> dict:
    """Score again from a stored opportunity (e.g. after a salesperson changes the problem basis)."""
    cited = [
        EvidenceRef(
            label=str(e.get("evidence_id") or ""),
            claim=str(e.get("claim", "")),
            source_url=str(e.get("source_url", "")),
            source_document_id=e.get("source_document_id"),
            excerpt=str(e.get("supporting_excerpt", "")),
            evidence_type=str(e.get("evidence_type", "inference")),
            verification=str(e.get("verification", "")),
        )
        for e in evidence_records
    ]
    return score(
        cited=cited,
        basis=basis,
        product_terms_matched=int(details.get("product_terms_matched") or 0),
        model_confidence=float(details.get("model_confidence") or 0),
        qualification_status=details.get("icp_status"),
        qualification_score=details.get("icp_score"),
    )


# ---- de-duplication ---------------------------------------------------------------------------

_STOP = frozenset(
    "a an and are as at be by for from has have in is it its of on or that the their them they this to "
    "with may might could can will would our we company companies business".split()
)


def problem_words(text: str) -> frozenset[str]:
    return frozenset(w.rstrip("s") for w in normalize_text(text).split() if len(w) > 2 and w not in _STOP)


def similar(a: frozenset[str], b: frozenset[str]) -> bool:
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= SIMILAR


def dedup_key(product_id: str, problem: str) -> str:
    words = " ".join(sorted(problem_words(problem)))
    return f"{product_id}:{words}"[:255]


# ---- assembling -------------------------------------------------------------------------------


@dataclass
class Candidate:
    product: ProductRef
    title: str
    business_problem: str
    problem_basis: ProblemBasis
    evidence: list[EvidenceRef]
    proposed_solution: str
    expected_business_outcome: str
    assumptions: list[str]
    missing_information: list[str]
    suggested_sales_questions: list[str]
    scores: dict
    dedup_key: str
    words: frozenset[str]
    original: dict

    @property
    def source_urls(self) -> list[str]:
        return list(dict.fromkeys(e.source_url for e in self.evidence if e.source_url))


@dataclass
class Existing:
    """An opportunity already stored for the company (to avoid suggesting it again)."""

    product_id: str | None
    business_problem: str
    review_status: str


@dataclass
class Assembly:
    candidates: list[Candidate]
    dropped: list[dict]  # {"title", "reason"}
    removed_claims: list[dict]


def assemble(
    hypotheses: list[OpportunityHypothesis],
    *,
    evidence: list[EvidenceRef],
    shortlist: ProductShortlist,
    company_texts: list[tuple[str, str]],
    qualification_status: str | None,
    qualification_score: float | None,
    existing: list[Existing],
) -> Assembly:
    by_evidence = {e.label.upper(): e for e in evidence}
    by_product = {p.label.upper(): p for p in shortlist.products}
    candidates: list[Candidate] = []
    dropped: list[dict] = []
    removed: list[dict] = []

    for hyp in hypotheses:
        title = hyp.title
        product = by_product.get(hyp.product_id.strip().upper())
        if product is None:
            dropped.append({"title": title, "reason": f'"{hyp.product_id}" is not one of our products'})
            continue
        cited = [
            by_evidence[i.strip().upper()] for i in dict.fromkeys(hyp.evidence_ids) if i.strip().upper() in by_evidence
        ]
        if not cited:
            dropped.append({"title": title, "reason": "No valid supporting evidence was cited"})
            continue

        claims: list[dict] = []
        problem = _clean_text(hyp.business_problem, claims, "business_problem")
        if not problem or forbidden_claims(title):
            removed.extend(claims)
            dropped.append({"title": title, "reason": "The problem statement made claims the evidence cannot support"})
            continue
        solution = _clean_text(hyp.proposed_solution, claims, "proposed_solution")
        outcome = _clean_text(hyp.expected_business_outcome, claims, "expected_business_outcome")
        assumptions = _clean_list(hyp.assumptions, claims, "assumptions")
        removed.extend({**c, "title": title} for c in claims)

        basis = ProblemBasis(hyp.problem_basis)
        direct = any(e.verification == "verified" and e.evidence_type == "direct_fact" for e in cited)
        if basis == ProblemBasis.VERIFIED_FACT and not direct:
            basis = ProblemBasis.INFERENCE  # only a verified, directly stated excerpt makes it a fact
        if all(e.verification == "partial" for e in cited) and basis == ProblemBasis.INFERENCE:
            basis = ProblemBasis.HYPOTHESIS

        cited_texts = [(f"evidence {e.label}", f"{e.claim} {e.excerpt}") for e in cited]
        matched = find_terms(product.match_terms, [*cited_texts, ("problem", problem)])
        words = problem_words(problem)

        twin = next(
            (x for x in existing if x.product_id == product.id and similar(words, problem_words(x.business_problem))),
            None,
        )
        if twin is not None:
            dropped.append(
                {
                    "title": title,
                    "reason": f"Already suggested for this product ({twin.review_status.replace('_', ' ')})",
                }
            )
            continue

        scores = score(
            cited=cited,
            basis=basis,
            product_terms_matched=len(matched),
            model_confidence=hyp.confidence,
            qualification_status=qualification_status,
            qualification_score=qualification_score,
        )
        candidate = Candidate(
            product=product,
            title=title,
            business_problem=problem,
            problem_basis=basis,
            evidence=cited,
            proposed_solution=solution,
            expected_business_outcome=outcome,
            assumptions=assumptions,
            missing_information=list(hyp.missing_information),
            suggested_sales_questions=list(hyp.suggested_sales_questions),
            scores=scores,
            dedup_key=dedup_key(product.id, problem),
            words=words,
            original=hyp.model_dump(),
        )
        same = next((c for c in candidates if c.product.id == product.id and similar(c.words, words)), None)
        if same is not None:
            keep, lose = (same, candidate) if _rank(same) >= _rank(candidate) else (candidate, same)
            if keep is candidate:
                candidates[candidates.index(same)] = candidate
            dropped.append({"title": lose.title, "reason": f'Duplicate of "{keep.title}"'})
            continue
        candidates.append(candidate)

    candidates.sort(key=lambda c: (-c.scores["priority_score"], -_rank(c)[1], c.title.lower()))
    return Assembly(candidates=candidates, dropped=dropped, removed_claims=removed)


def _rank(c: Candidate) -> tuple[float, float]:
    """Capped confidence first; the uncapped value breaks ties between equally capped candidates."""
    return c.scores["confidence_score"], c.scores["details"]["uncapped_confidence"]


def input_hash(**parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()
