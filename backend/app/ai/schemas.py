"""Structured outputs the model must produce, validated with Pydantic.

The same models produce the JSON schema sent to Ollama (which constrains the reply) and validate
the reply afterwards. Validators tidy harmless variations (confidence given as 0-100, "fact"
instead of "direct_fact", empty or repeated list items) but never invent content.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Item = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
ItemList = Annotated[list[Item], Field(default_factory=list, max_length=10)]

_EVIDENCE_TYPES = {
    "direct_fact": "direct_fact",
    "fact": "direct_fact",
    "direct": "direct_fact",
    "stated": "direct_fact",
    "inference": "inference",
    "inferred": "inference",
}


def _confidence(value: object) -> object:
    """Accept 0-1 or 0-100 (some models answer in percent)."""
    if isinstance(value, int | float) and 1 < value <= 100:
        return value / 100
    return value


def _clean_list(value: object) -> object:
    if not isinstance(value, list):
        return value
    seen: set[str] = set()
    cleaned = []
    for item in value:
        text = str(item).strip() if item is not None else ""
        if text and text.lower() not in seen:
            seen.add(text.lower())
            cleaned.append(text[:300])
    return cleaned


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    claim: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
    source_url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2048)] = Field(
        description="URL of the source the excerpt comes from, exactly as given"
    )
    supporting_excerpt: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)] = Field(
        description="Exact words copied from that source"
    )
    evidence_type: Literal["direct_fact", "inference"]
    confidence: float = Field(ge=0, le=1)

    @field_validator("evidence_type", mode="before")
    @classmethod
    def _evidence_type(cls, value: object) -> object:
        return _EVIDENCE_TYPES.get(str(value).strip().lower().replace(" ", "_"), value)

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, value: object) -> object:
        return _confidence(value)


class CompanyResearchOutput(BaseModel):
    """Research about one company, from its own website only."""

    model_config = ConfigDict(extra="ignore")

    company_summary: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1500)] = Field(
        description="2-4 sentences on what the company does, or 'Unknown'"
    )
    business_model: Annotated[str, StringConstraints(strip_whitespace=True, max_length=800)] = Field(
        description="How the company makes money, or 'Unknown'"
    )
    products_and_services: ItemList
    industries_served: ItemList
    customer_segments: ItemList
    locations: ItemList
    technologies: ItemList = Field(description="Only technologies explicitly named in the sources")
    operational_signals: ItemList
    growth_signals: ItemList
    expansion_signals: ItemList
    hiring_signals: ItemList
    digital_transformation_signals: ItemList
    potential_challenges: ItemList = Field(description="Hypotheses; each needs an inference evidence item")
    unknown_information: ItemList = Field(description="Important things the sources do not say")
    confidence: float = Field(ge=0, le=1, description="Overall confidence, 0 to 1")
    evidence: Annotated[list[EvidenceItem], Field(default_factory=list, max_length=15)]

    @field_validator(
        "products_and_services",
        "industries_served",
        "customer_segments",
        "locations",
        "technologies",
        "operational_signals",
        "growth_signals",
        "expansion_signals",
        "hiring_signals",
        "digital_transformation_signals",
        "potential_challenges",
        "unknown_information",
        mode="before",
    )
    @classmethod
    def _lists(cls, value: object) -> object:
        return _clean_list(value)

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, value: object) -> object:
        return _confidence(value)

    @field_validator("company_summary", "business_model", mode="before")
    @classmethod
    def _blank_is_unknown(cls, value: object) -> object:
        return "Unknown" if value is None or (isinstance(value, str) and not value.strip()) else value


LIST_FIELDS = (
    "products_and_services",
    "industries_served",
    "customer_segments",
    "locations",
    "technologies",
    "operational_signals",
    "growth_signals",
    "expansion_signals",
    "hiring_signals",
    "digital_transformation_signals",
    "potential_challenges",
    "unknown_information",
)


def ollama_schema(model: type[BaseModel]) -> dict:
    """JSON schema for constrained decoding: every field required, so the model cannot skip one."""
    schema = model.model_json_schema()

    def require_all(node: dict) -> None:
        if node.get("type") == "object" and "properties" in node:
            node["required"] = list(node["properties"])
        for value in node.get("$defs", {}).values():
            require_all(value)

    require_all(schema)
    return schema


# ---- opportunity discovery ---------------------------------------------------------------------

_BASIS = {
    "verified_fact": "verified_fact",
    "fact": "verified_fact",
    "direct_fact": "verified_fact",
    "verified": "verified_fact",
    "inference": "inference",
    "inferred": "inference",
    "hypothesis": "hypothesis",
    "assumption": "hypothesis",
}

Sentence = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class OpportunityHypothesis(BaseModel):
    """One possible sales opportunity, tied to one of our products and to cited evidence."""

    model_config = ConfigDict(extra="ignore")

    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=150)]
    product_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] = Field(
        description="Id of the matched product, e.g. P1"
    )
    business_problem: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=700)]
    problem_basis: Literal["verified_fact", "inference", "hypothesis"]
    evidence_ids: Annotated[list[Annotated[str, StringConstraints(max_length=10)]], Field(max_length=6)] = Field(
        description="Ids of the evidence items supporting the problem, e.g. E2"
    )
    proposed_solution: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=700)]
    expected_business_outcome: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
    confidence: float = Field(ge=0, le=1)
    assumptions: Annotated[list[Sentence], Field(default_factory=list, max_length=5)]
    missing_information: Annotated[list[Sentence], Field(default_factory=list, max_length=5)]
    suggested_sales_questions: Annotated[list[Sentence], Field(default_factory=list, max_length=6)]

    @field_validator("problem_basis", mode="before")
    @classmethod
    def _basis(cls, value: object) -> object:
        return _BASIS.get(str(value).strip().lower().replace(" ", "_"), value)

    @field_validator("confidence", mode="before")
    @classmethod
    def _conf(cls, value: object) -> object:
        return _confidence(value)

    @field_validator("assumptions", "missing_information", "suggested_sales_questions", "evidence_ids", mode="before")
    @classmethod
    def _lists(cls, value: object) -> object:
        return _clean_list(value)


class OpportunityDiscoveryOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    opportunities: Annotated[list[OpportunityHypothesis], Field(default_factory=list, max_length=5)]
    no_fit_reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = Field(
        default="", description="When there are no opportunities, why our offering does not fit"
    )
