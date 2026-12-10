"""AI company research: prepare website sources, ask the model, validate, verify evidence.

Only this module and the prompts know how research is phrased; the model is reached solely through
the AIProvider abstraction. Deterministic work stays in Python:

- choosing and ordering pages, removing repeated paragraphs, enforcing a size budget;
- neutralizing prompt injection (delimiter escaping, removal of text addressed to AI systems);
- parsing and validating the JSON reply, retrying a limited number of times;
- checking that each cited excerpt really appears in the cited page.
"""

import hashlib
import json
import logging
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlsplit

from pydantic import ValidationError

from app.ai.base import AIProvider, ChatMessage, GenerationOptions
from app.ai.prompt_manager import PromptManager
from app.ai.schemas import LIST_FIELDS, CompanyResearchOutput
from app.core.config import Settings
from app.crawler.links import CATEGORY_RANK
from app.models.enums import ConfidenceLevel, PageCategory

logger = logging.getLogger(__name__)

PROMPT_NAME = "company_research"

# Text in a web page that tries to instruct an AI system. Such paragraphs are removed and reported.
_INJECTION = re.compile(
    r"\b(ignore|disregard|forget|override)\b.{0,40}\b(previous|prior|above|earlier|all|any|system|your)\b.{0,30}"
    r"\b(instructions?|prompts?|rules?|directions?)\b"
    r"|\b(you are|act as|pretend to be|you're) (now )?(an? )?(ai|assistant|chatgpt|language model|llm)\b"
    r"|\b(system prompt|developer message|jailbreak)\b"
    r"|^\s*(system|assistant|developer)\s*:"
    r"|\b(respond|reply|answer|output) (only )?with\b.{0,40}\b(json|yes|the following)\b",
    re.IGNORECASE | re.MULTILINE,
)
_DELIMITER = re.compile(r"</?\s*sources?\b", re.IGNORECASE)
_PARAGRAPHS = re.compile(r"\n\s*\n")
_NORMALIZE_SPACE = re.compile(r"\s+")
_MARKUP = re.compile(r"[*_#`>\[\]()|~]+")
_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "\xa0": " "})
_WORDS = re.compile(r"[a-z0-9][a-z0-9'-]+")


class SourceDocumentLike(Protocol):
    id: object
    source_url: str | None
    page_title: str | None
    extracted_text: str | None
    content_hash: str | None
    evidence_metadata: dict | None


@dataclass
class PreparedSource:
    label: str  # "S1", "S2", ... as shown to the model
    document_id: object
    url: str
    title: str
    category: str
    content_hash: str
    text: str  # what the model sees
    original_text: str  # what excerpts are checked against


@dataclass
class ResearchInput:
    sources: list[PreparedSource]
    rendered: str
    input_hash: str
    chars: int
    truncated: bool
    injection_warnings: list[dict] = field(default_factory=list)


@dataclass
class ResearchResult:
    output: CompanyResearchOutput
    removed_ungrounded: dict[str, list[str]]
    evidence: list[dict]
    confidence_level: ConfidenceLevel
    attempts: int
    prompt_tokens: int | None
    completion_tokens: int | None
    duration_ms: int
    model: str


class ResearchFailed(Exception):
    def __init__(
        self, message: str, *, attempts: int, prompt_tokens: int | None, completion_tokens: int | None, duration_ms: int
    ) -> None:
        super().__init__(message)
        self.attempts = attempts
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.duration_ms = duration_ms


# ---- preparing the input --------------------------------------------------------------------


def _norm(text: str) -> str:
    text = _MARKUP.sub(" ", text.translate(_QUOTES).lower())
    return _NORMALIZE_SPACE.sub(" ", text).strip()


def _attr(value: str) -> str:
    return _NORMALIZE_SPACE.sub(" ", value.replace('"', "'")).strip()[:300]


def _rank(document: SourceDocumentLike) -> tuple[int, int]:
    category = (document.evidence_metadata or {}).get("category", "")
    try:
        rank = CATEGORY_RANK[PageCategory(category)]
    except ValueError:
        rank = 99
    return rank, len(document.source_url or "")


def prepare_sources(
    documents: Sequence[SourceDocumentLike], settings: Settings, *, model: str, prompt_version: str
) -> ResearchInput:
    """Order pages by usefulness, drop repeated content, neutralize injection, respect the budget."""
    unique: dict[str, SourceDocumentLike] = {}
    for doc in documents:  # newest first: keep one document per content hash and per URL
        text = (doc.extracted_text or "").strip()
        if not text or not doc.content_hash:
            continue
        key_url = (doc.source_url or "").rstrip("/").lower()
        if doc.content_hash in {d.content_hash for d in unique.values()} or key_url in unique:
            continue
        unique[key_url] = doc

    seen_paragraphs: set[str] = set()
    warnings: list[dict] = []
    prepared: list[PreparedSource] = []
    budget = settings.ai_max_input_chars
    truncated = False
    for doc in sorted(unique.values(), key=_rank):
        kept: list[str] = []
        size = 0
        for paragraph in _PARAGRAPHS.split(doc.extracted_text or ""):
            paragraph = paragraph.strip()
            key = _norm(paragraph)
            if len(key) < 3 or key in seen_paragraphs:
                continue  # repeated boilerplate (menus, footers, cookie notes) is sent once
            seen_paragraphs.add(key)
            if _INJECTION.search(paragraph):
                warnings.append({"source_url": doc.source_url, "excerpt": paragraph[:160]})
                paragraph = "[Removed: text addressed to AI systems]"
            paragraph = _DELIMITER.sub("[tag]", paragraph)
            room = min(settings.ai_max_chars_per_source - size, budget - size)
            if room <= 0:
                truncated = True
                break
            if len(paragraph) > room:
                paragraph = paragraph[:room].rsplit(" ", 1)[0] + " …"
                truncated = True
            kept.append(paragraph)
            size += len(paragraph) + 2
        if not kept:
            continue
        budget -= size
        prepared.append(
            PreparedSource(
                label=f"S{len(prepared) + 1}",
                document_id=doc.id,
                url=doc.source_url or "",
                title=doc.page_title or "",
                category=(doc.evidence_metadata or {}).get("category", "page"),
                content_hash=doc.content_hash or "",
                text="\n\n".join(kept),
                original_text=doc.extracted_text or "",
            )
        )
        if budget <= 200:
            truncated = truncated or len(prepared) < len(unique)
            break

    rendered = "\n".join(
        f'<source id="{s.label}" url="{_attr(s.url)}" title="{_attr(s.title)}" page_type="{s.category}">\n'
        f"{s.text}\n</source>"
        for s in prepared
    )
    rendered = f"<sources>\n{rendered}\n</sources>" if prepared else "<sources>\n</sources>"
    fingerprint = json.dumps(
        {
            "prompt": prompt_version,
            "model": model,
            "budget": [settings.ai_max_input_chars, settings.ai_max_chars_per_source],
            "sources": [[s.url, s.content_hash] for s in prepared],
        },
        sort_keys=True,
    )
    return ResearchInput(
        sources=prepared,
        rendered=rendered,
        input_hash=hashlib.sha256(fingerprint.encode()).hexdigest(),
        chars=len(rendered),
        truncated=truncated,
        injection_warnings=warnings,
    )


# ---- reading the reply ------------------------------------------------------------------------


def extract_json(text: str) -> dict:
    """The JSON object in a reply, tolerating code fences or stray text around it."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object in the reply")
    value = json.loads(cleaned[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("the reply is not a JSON object")
    return value


def _short_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        parts = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:5]]
        return "; ".join(parts)
    return str(exc)[:300]


# ---- evidence -------------------------------------------------------------------------------


def _url_key(url: str) -> str:
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    return f"{host}{parts.path.rstrip('/')}"


def verify_evidence(output: CompanyResearchOutput, sources: Sequence[PreparedSource]) -> list[dict]:
    """Check each excerpt against the page it cites.

    verified: the excerpt appears in the page; partial: most of its words do; not_found: it does
    not appear (possible hallucination); unknown_source: the cited URL was not one of the sources.
    """
    by_url = {_url_key(s.url): s for s in sources}
    by_label = {s.label.lower(): s for s in sources}
    records = []
    for item in output.evidence:
        source = by_label.get(item.source_url.strip().lower()) or by_url.get(_url_key(item.source_url))
        excerpt = _norm(item.supporting_excerpt)
        if source is None:
            status = "unknown_source"
        elif len(excerpt) < 8:
            status = "not_found"
        else:
            page = _norm(source.original_text)
            if excerpt in page:
                status = "verified"
            else:
                words = _WORDS.findall(excerpt)
                page_words = set(_WORDS.findall(page))
                hit = sum(w in page_words for w in words) / len(words) if words else 0
                status = "partial" if hit >= 0.8 else "not_found"
        records.append(
            {
                "claim": item.claim,
                "source_url": source.url if source else item.source_url,
                "source_document_id": str(source.document_id) if source else None,
                "supporting_excerpt": item.supporting_excerpt,
                "evidence_type": item.evidence_type,
                "confidence": round(item.confidence, 2),
                "verification": status,
            }
        )
    return records


def ground_technologies(output: CompanyResearchOutput, sources: Sequence[PreparedSource]) -> list[str]:
    """Keep only technologies named in the pages that were sent; return the ones removed.

    The prompt already forbids inventing technologies; this enforces it in code.
    """
    pages = _norm(" ".join(s.original_text for s in sources))
    kept, removed = [], []
    for tech in output.technologies:
        (kept if _norm(tech) and _norm(tech) in pages else removed).append(tech)
    output.technologies = kept
    return removed


def confidence_level(output: CompanyResearchOutput, evidence: Sequence[dict]) -> ConfidenceLevel:
    """Overall level from the model's confidence, discounted when its evidence does not check out
    and when there is little evidence (fewer than six items)."""
    if not evidence or output.confidence <= 0:
        return ConfidenceLevel.UNKNOWN
    support = sum(
        1.0 if e["verification"] == "verified" else 0.5 if e["verification"] == "partial" else 0.0 for e in evidence
    )
    score = output.confidence * (0.4 + 0.6 * support / len(evidence)) * min(1.0, len(evidence) / 6)
    if score >= 0.7:
        return ConfidenceLevel.HIGH
    if score >= 0.45:
        return ConfidenceLevel.MEDIUM
    return ConfidenceLevel.LOW


def is_empty(output: CompanyResearchOutput) -> bool:
    return output.company_summary.lower() == "unknown" and not any(getattr(output, f) for f in LIST_FIELDS[:-1])


# ---- the model call -------------------------------------------------------------------------


class CompanyResearchAI:
    def __init__(self, provider: AIProvider, settings: Settings, prompts: PromptManager | None = None) -> None:
        self.provider = provider
        self.settings = settings
        self.template = (prompts or PromptManager()).get(PROMPT_NAME)

    @property
    def prompt_version(self) -> str:
        return self.template.version

    def research(
        self, *, company_name: str, website: str, supplied_facts: str, research_input: ResearchInput
    ) -> ResearchResult:
        messages = self.template.render(
            company_name=_attr(company_name),
            website=_attr(website or "unknown"),
            supplied_facts=_attr(supplied_facts) or "none",
            sources=research_input.rendered,
        )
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
                output = CompanyResearchOutput.model_validate(extract_json(response.content))
            except (ValueError, ValidationError) as exc:
                last_error = _short_error(exc)
                logger.warning("invalid research reply", extra={"attempt": attempts, "error": last_error})
                messages = [
                    *messages,
                    ChatMessage("assistant", response.content[:4000]),
                    ChatMessage(
                        "user",
                        f"That reply was not valid ({last_error}). Reply again with only the JSON object that "
                        "matches the schema, using only the sources.",
                    ),
                ]
                continue
            removed = ground_technologies(output, research_input.sources)
            evidence = verify_evidence(output, research_input.sources)
            return ResearchResult(
                output=output,
                removed_ungrounded={"technologies": removed} if removed else {},
                evidence=evidence,
                confidence_level=confidence_level(output, evidence),
                attempts=attempts,
                prompt_tokens=prompt_tokens or None,
                completion_tokens=completion_tokens or None,
                duration_ms=int((time.perf_counter() - started) * 1000),
                model=response.model,
            )
        raise ResearchFailed(
            f"The model did not return valid research after {attempts} attempt(s): {last_error}",
            attempts=attempts,
            prompt_tokens=prompt_tokens or None,
            completion_tokens=completion_tokens or None,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )
