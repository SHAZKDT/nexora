"""The Ideal Customer Profile an administrator configures. Stored as JSON on each ICP version.

Nothing here describes a particular customer profile: every list starts empty and categories with no
configuration are simply not scored. Only the default weights and thresholds are provided.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Term = Annotated[str, Field(min_length=1, max_length=120)]
TermList = Annotated[list[Term], Field(default_factory=list, max_length=200)]

CATEGORIES = (
    "industry_fit",
    "company_size_fit",
    "geographic_fit",
    "product_relevance",
    "operational_need",
    "growth_signals",
    "technology_fit",
    "evidence_quality",
)

RuleField = Literal["industry", "country", "region", "employee_range", "revenue_range", "any_text"]


def _clean_terms(value: object) -> object:
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        return value
    seen: set[str] = set()
    out = []
    for item in value:
        text = " ".join(str(item).split()).strip()
        if text and text.lower() not in seen:
            seen.add(text.lower())
            out.append(text)
    return out


class DisqualificationRule(BaseModel):
    """A hard rule: when it matches, the company is disqualified whatever its score.

    field: what to test. industry/country/region/employee_range/revenue_range use the company's
    supplied data and research; any_text searches the supplied data and research text.
    """

    model_config = ConfigDict(extra="forbid")

    field: RuleField
    values: TermList
    reason: Annotated[str, Field(min_length=1, max_length=300)]

    @field_validator("values", mode="before")
    @classmethod
    def _clean(cls, value: object) -> object:
        return _clean_terms(value)

    @field_validator("values")
    @classmethod
    def _not_empty(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError("a rule needs at least one value")
        return value


class Weights(BaseModel):
    """Relative importance of each category. Any non-negative numbers; they are normalized."""

    model_config = ConfigDict(extra="forbid")

    industry_fit: float = Field(20, ge=0, le=100)
    company_size_fit: float = Field(10, ge=0, le=100)
    geographic_fit: float = Field(15, ge=0, le=100)
    product_relevance: float = Field(20, ge=0, le=100)
    operational_need: float = Field(15, ge=0, le=100)
    growth_signals: float = Field(5, ge=0, le=100)
    technology_fit: float = Field(5, ge=0, le=100)
    evidence_quality: float = Field(10, ge=0, le=100)

    @model_validator(mode="after")
    def _some_weight(self) -> "Weights":
        if sum(getattr(self, c) for c in CATEGORIES) <= 0:
            raise ValueError("at least one weight must be above zero")
        return self


class Thresholds(BaseModel):
    model_config = ConfigDict(extra="forbid")

    strong_fit: float = Field(75, ge=0, le=100)
    potential_fit: float = Field(50, ge=0, le=100)
    # Share of the total weight that must have known data; below it the result is "needs review".
    min_coverage: float = Field(0.5, ge=0, le=1)

    @model_validator(mode="after")
    def _ordered(self) -> "Thresholds":
        if self.potential_fit > self.strong_fit:
            raise ValueError("potential_fit must not be above strong_fit")
        return self


class ICPCriteria(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_industries: TermList
    excluded_industries: TermList  # matching one is a hard disqualification
    target_countries: TermList
    target_regions: TermList  # e.g. "DACH", "Nordics", "Europe", "North America"
    preferred_company_sizes: TermList  # employee ranges such as "51-200", "1000+"
    revenue_ranges: TermList  # e.g. "$10M-$50M"; only used when a company's revenue is known
    preferred_business_models: TermList  # e.g. "B2B", "manufacturer", "subscription"
    target_technologies: TermList
    operational_characteristics: TermList  # e.g. "warehouse", "field service", "fleet"
    business_challenges: TermList  # problems our offering solves
    positive_signals: TermList  # small bonus when found
    negative_signals: TermList  # small penalty when found (not a disqualification)
    disqualification_rules: Annotated[list[DisqualificationRule], Field(default_factory=list, max_length=50)]
    weights: Weights = Field(default_factory=Weights)
    thresholds: Thresholds = Field(default_factory=Thresholds)

    @field_validator(
        "target_industries",
        "excluded_industries",
        "target_countries",
        "target_regions",
        "preferred_company_sizes",
        "revenue_ranges",
        "preferred_business_models",
        "target_technologies",
        "operational_characteristics",
        "business_challenges",
        "positive_signals",
        "negative_signals",
        mode="before",
    )
    @classmethod
    def _terms(cls, value: object) -> object:
        return _clean_terms(value)
