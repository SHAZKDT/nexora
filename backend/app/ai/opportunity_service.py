"""Opportunity discovery with the local model: render the inputs, call the model, validate.

The model only reads and proposes. What it may cite is numbered here (evidence "E1", products
"P1"); app.opportunities.rules checks every citation and computes all scores afterwards.
Research findings were produced from untrusted web pages, so they are neutralized again here.
"""

import logging
import time
from dataclasses import dataclass

from pydantic import ValidationError

from app.ai.base import AIProvider, ChatMessage, GenerationOptions
from app.ai.prompt_manager import PromptManager
from app.ai.research_service import _DELIMITER, _INJECTION, _attr, _short_error, extract_json
from app.ai.schemas import OpportunityDiscoveryOutput
from app.core.config import Settings
from app.opportunities.rules import EvidenceRef, ProductRef

logger = logging.getLogger(__name__)

PROMPT_NAME = "opportunity_discovery"

# Research fields shown to the model, in this order.
FINDING_FIELDS = (
    ("business_model", "Business model"),
    ("products_and_services", "Their products and services"),
    ("industries_served", "Industries they serve"),
    ("customer_segments", "Their customer segments"),
    ("operational_signals", "Operational signals"),
    ("growth_signals", "Growth signals"),
    ("expansion_signals", "Expansion signals"),
    ("hiring_signals", "Hiring signals"),
    ("digital_transformation_signals", "Digital transformation signals"),
    ("technologies", "Technologies named on their website"),
    ("potential_challenges", "Possible challenges (research hypotheses, unconfirmed)"),
)


def safe(text: object, limit: int = 300) -> str:
    """One line of untrusted text: no instructions to AI systems, no delimiters, bounded length."""
    value = " ".join(str(text or "").split())
    if _INJECTION.search(value):
        return "[Removed: text addressed to AI systems]"
    value = _DELIMITER.sub("[tag]", value).replace("<", "‹").replace(">", "›")
    return value[:limit] + (" …" if len(value) > limit else "")


def render_findings(summary: str | None, findings: dict) -> str:
    lines = [f"- Summary: {safe(summary, 600) or 'unknown'}"]
    for key, label in FINDING_FIELDS:
        value = findings.get(key)
        if not value:
            continue
        if isinstance(value, list):
            items = "; ".join(safe(v, 160) for v in value[:10])
            lines.append(f"- {label}: {items}")
        else:
            lines.append(f"- {label}: {safe(value, 400)}")
    return "<findings>\n" + "\n".join(lines) + "\n</findings>"


def render_evidence(evidence: list[EvidenceRef]) -> str:
    lines = [
        f"{e.label} [{e.verification}, {e.evidence_type.replace('_', ' ')}] {safe(e.claim, 250)} — "
        f'excerpt: "{safe(e.excerpt, 350)}" (page: {_attr(e.source_url)})'
        for e in evidence
    ]
    return "<evidence>\n" + "\n".join(lines) + "\n</evidence>"


def render_products(products: list[ProductRef]) -> str:
    def part(label: str, values: tuple[str, ...]) -> str:
        return f"; {label}: {', '.join(values)}" if values else ""

    lines = [
        f'{p.label} "{p.name}"'
        + (f": {' '.join(p.description.split())[:500]}" if p.description else "")
        + part("problems solved", p.problems_solved)
        + part("operational challenges addressed", p.operational_challenges)
        + part("business outcomes", p.business_outcomes)
        + part("target industries", p.target_industries)
        + part("target company types", p.target_company_types)
        + part("keywords", p.keywords)
        for p in products
    ]
    return "\n".join(lines)


@dataclass
class DiscoveryResult:
    output: OpportunityDiscoveryOutput
    attempts: int
    prompt_tokens: int | None
    completion_tokens: int | None
    duration_ms: int
    model: str


class DiscoveryFailed(Exception):
    def __init__(
        self, message: str, *, attempts: int, prompt_tokens: int | None, completion_tokens: int | None, duration_ms: int
    ) -> None:
        super().__init__(message)
        self.attempts = attempts
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.duration_ms = duration_ms


class OpportunityDiscoveryAI:
    def __init__(self, provider: AIProvider, settings: Settings, prompts: PromptManager | None = None) -> None:
        self.provider = provider
        self.settings = settings
        self.template = (prompts or PromptManager()).get(PROMPT_NAME)

    @property
    def prompt_version(self) -> str:
        return self.template.version

    def messages(self, **values: str) -> list[ChatMessage]:
        return self.template.render(**values)

    def discover(self, messages: list[ChatMessage]) -> DiscoveryResult:
        options = GenerationOptions(
            json_schema=self.template.json_schema(),
            temperature=self.settings.ai_temperature,
            max_output_tokens=self.settings.ai_max_output_tokens,
        )
        prompt_tokens = completion_tokens = 0
        started = time.perf_counter()
        last_error = "no reply"
        attempts = 0
        for attempts in range(1, self.settings.ai_max_retries + 2):
            response = self.provider.chat(messages, options)
            prompt_tokens += response.prompt_tokens or 0
            completion_tokens += response.completion_tokens or 0
            try:
                output = OpportunityDiscoveryOutput.model_validate(extract_json(response.content))
            except (ValueError, ValidationError) as exc:
                last_error = _short_error(exc)
                logger.warning("invalid opportunity reply", extra={"attempt": attempts, "error": last_error})
                messages = [
                    *messages,
                    ChatMessage("assistant", response.content[:4000]),
                    ChatMessage(
                        "user",
                        f"That reply was not valid ({last_error}). Reply again with only the JSON object that "
                        "matches the schema, citing only the listed evidence and product ids.",
                    ),
                ]
                continue
            return DiscoveryResult(
                output=output,
                attempts=attempts,
                prompt_tokens=prompt_tokens or None,
                completion_tokens=completion_tokens or None,
                duration_ms=int((time.perf_counter() - started) * 1000),
                model=response.model,
            )
        raise DiscoveryFailed(
            f"The model did not return valid opportunities after {attempts} attempt(s): {last_error}",
            attempts=attempts,
            prompt_tokens=prompt_tokens or None,
            completion_tokens=completion_tokens or None,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
