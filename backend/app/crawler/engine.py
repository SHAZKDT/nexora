"""Crawl one company website: pick the useful pages, fetch them politely, store their text.

Flow per page: policy check -> robots.txt -> per-domain delay -> fetch (with retries) ->
scope/blocked/size checks -> de-duplicate by content hash -> store SourceDocument -> queue
relevant links. Each page is committed as it completes, so progress is visible and partial work
survives a failure. Cancellation is checked between pages.
"""

import asyncio
import hashlib
import heapq
import logging
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.crawler.detection import detect_block
from app.crawler.fetcher import FetchedPage, FetchError, PageFetcher
from app.crawler.links import categorize, priority
from app.crawler.policy import ALLOWED_CONTENT_TYPES, CrawlScope, PolicyViolation, check_url, normalize_url
from app.crawler.ratelimit import DomainRateLimiter
from app.crawler.robots import RobotsCache
from app.db.base import utcnow
from app.models.enums import CrawlJobStatus, CrawlPageStatus, CrawlStatus, PageCategory, SourceType
from app.models.jobs import CrawlJob, CrawlPage
from app.models.research import SourceDocument

logger = logging.getLogger(__name__)

MIN_TEXT_CHARS = 40
_WHITESPACE = re.compile(r"[ \t]+")
_BLANK_LINES = re.compile(r"\n{3,}")


def clean_text(text: str, limit: int) -> str:
    text = _WHITESPACE.sub(" ", text.replace("\r", ""))
    text = _BLANK_LINES.sub("\n\n", "\n".join(line.strip() for line in text.split("\n")))
    return text.strip()[:limit]


def content_hash(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).lower().encode("utf-8")).hexdigest()


@dataclass(order=True)
class _Queued:
    priority: int
    order: int
    page: CrawlPage = field(compare=False)


class CrawlEngine:
    def __init__(
        self,
        session: Session,
        settings: Settings,
        fetcher: PageFetcher,
        robots: RobotsCache,
        limiter: DomainRateLimiter,
        blocked_reason=None,  # noqa: ANN001 - callable(host) -> str | None from the network guard
    ) -> None:
        self.session = session
        self.settings = settings
        self.fetcher = fetcher
        self.robots = robots
        self.limiter = limiter
        self.blocked_reason = blocked_reason or (lambda host: None)
        self._queue: list[_Queued] = []
        self._seen: set[str] = set()
        self._per_category: dict[PageCategory, int] = {}
        self._order = 0
        self._first_error: str | None = None

    # ---- public ------------------------------------------------------------------------------

    async def run(self, job: CrawlJob) -> None:
        settings = self.settings
        scope = CrawlScope(tuple(job.scope_domains or []))
        deadline = time.monotonic() + settings.crawl_job_timeout_seconds
        stop_reason: str | None = None

        self._enqueue(job, normalize_url(job.start_url), PageCategory.HOMEPAGE, depth=0)
        self.session.commit()

        attempted = 0
        while self._queue and attempted < settings.crawl_max_pages:
            if self._cancel_requested(job):
                stop_reason = "cancelled"
                break
            if time.monotonic() > deadline:
                stop_reason = "time limit reached"
                break
            page = heapq.heappop(self._queue).page
            # Per-category cap applied when picking, so the best-ranked page of each kind wins.
            if self._per_category.get(page.category, 0) >= self._category_limit(page.category):
                self._skipped(job, page, "Enough pages of this kind")
                continue
            self._per_category[page.category] = self._per_category.get(page.category, 0) + 1
            attempted += 1
            await self._process(job, page, scope)
            self.session.commit()
            if (
                page.category == PageCategory.HOMEPAGE
                and page.depth == 0
                and page.status
                in (
                    CrawlPageStatus.BLOCKED,
                    CrawlPageStatus.FAILED,
                )
            ):
                break  # nothing else is reachable without the start page

        # Pages selected but not fetched (page budget, cancellation or time limit).
        for item in self._queue:
            item.page.status = CrawlPageStatus.SKIPPED
            item.page.error = "Not fetched: " + (stop_reason or "page limit reached")
        self._finish(job, stop_reason)
        self.session.commit()

    # ---- per page ------------------------------------------------------------------------------

    async def _process(self, job: CrawlJob, page: CrawlPage, scope: CrawlScope) -> None:
        settings = self.settings
        url = page.url
        host = (urlsplit(url).hostname or "").lower()
        try:
            check_url(url, settings)
        except PolicyViolation as exc:
            return self._blocked(job, page, str(exc))

        rules = await asyncio.to_thread(self.robots.rules_for, url)
        guard = self.blocked_reason(host)
        if rules.disallow_all and guard:  # robots.txt was unreachable because the address is forbidden
            if page.depth == 0:
                job.robots_allowed = None
            return self._blocked(job, page, f"Blocked by network policy: {guard}")
        if page.depth == 0:
            job.robots_allowed = rules.allows(url, settings.crawl_user_agent)
        if not rules.allows(url, settings.crawl_user_agent):
            return self._blocked(job, page, f"Disallowed by robots.txt ({rules.note})")
        delay = settings.crawl_domain_delay_seconds
        robots_delay = rules.crawl_delay(settings.crawl_user_agent)
        if robots_delay:
            delay = max(delay, min(robots_delay, settings.crawl_max_crawl_delay_seconds))

        result: FetchedPage | None = None
        started = time.monotonic()
        for attempt in range(settings.crawl_page_retries + 1):
            await asyncio.to_thread(self.limiter.wait, host, delay)
            page.attempts = attempt + 1
            try:
                result = await self.fetcher.fetch(url)
            except FetchError as exc:
                guard = self.blocked_reason(host)
                if guard:
                    return self._blocked(job, page, f"Blocked by network policy: {guard}")
                if exc.transient and attempt < settings.crawl_page_retries:
                    await asyncio.sleep(settings.crawl_retry_backoff_seconds * (2**attempt))
                    continue
                return self._failed(job, page, str(exc))
            if result.status_code in (429, 500, 502, 503, 504) and attempt < settings.crawl_page_retries:
                await asyncio.sleep(settings.crawl_retry_backoff_seconds * (2**attempt))
                continue
            break
        assert result is not None
        page.duration_ms = int((time.monotonic() - started) * 1000)
        page.http_status = result.status_code
        page.fetched_at = utcnow()

        final_url = normalize_url(result.final_url)
        page.final_url = final_url[:2048]
        if not scope.allows(final_url):
            return self._blocked(
                job, page, f"Redirected to {urlsplit(final_url).hostname}, which is not one of the company's domains"
            )
        reason = detect_block(result.status_code, result.title, result.html, result.text)
        if reason:
            return self._blocked(job, page, reason)
        if result.status_code is not None and result.status_code >= 400:
            return self._failed(job, page, f"HTTP {result.status_code}")
        content_type = (result.content_type or "text/html").split(";")[0].strip().lower()
        if content_type not in ALLOWED_CONTENT_TYPES:
            return self._skipped(job, page, f"Not a web page ({content_type})")
        if len(result.html.encode("utf-8", errors="ignore")) > settings.crawl_max_page_bytes:
            return self._skipped(job, page, "Page is larger than the size limit")
        if self._key(final_url) != self._key(url) and self._key(final_url) in self._seen:
            page.status = CrawlPageStatus.DUPLICATE
            page.error = "Redirects to a page already in this crawl"
            job.pages_fetched += 1
            return None

        self._seen.add(self._key(final_url))
        self._store(job, page, result, final_url, content_type)
        if page.depth < settings.crawl_max_depth:
            self._discover(job, page, result, final_url, scope)
        return None

    def _store(self, job: CrawlJob, page: CrawlPage, result: FetchedPage, final_url: str, content_type: str) -> None:
        text = clean_text(result.text, self.settings.crawl_max_text_chars)
        if len(text) < MIN_TEXT_CHARS:
            # Nothing to use as evidence; storing it would also make every empty page a "duplicate".
            return self._skipped(job, page, "No readable text on the page")
        digest = content_hash(text)
        existing = self.session.scalars(
            select(SourceDocument.id).where(
                SourceDocument.company_id == job.company_id, SourceDocument.content_hash == digest
            )
        ).first()
        job.pages_fetched += 1
        if existing:
            page.status = CrawlPageStatus.DUPLICATE
            page.source_document_id = existing
            page.error = "Same content as a page already stored for this company"
            return
        document = SourceDocument(
            company_id=job.company_id,
            crawl_job_id=job.id,
            source_url=final_url,
            source_type=SourceType.WEBSITE_PAGE,
            page_title=result.title or None,
            extracted_text=text,
            content_hash=digest,
            http_status=result.status_code,
            fetched_at=page.fetched_at,
            crawl_status=CrawlStatus.FETCHED,
            evidence_metadata={
                "category": page.category.value,
                "requested_url": page.url,
                "final_url": final_url,
                "depth": page.depth,
                "content_type": content_type,
                "html_bytes": len(result.html.encode("utf-8", errors="ignore")),
                "text_chars": len(text),
                "rendered_with": "chromium (crawl4ai)",
                "robots_txt": "allowed",
            },
        )
        self.session.add(document)
        self.session.flush()
        page.status = CrawlPageStatus.FETCHED
        page.source_document_id = document.id

    def _discover(self, job: CrawlJob, page: CrawlPage, result: FetchedPage, base: str, scope: CrawlScope) -> None:
        for href, label in result.links[: self.settings.crawl_max_links_considered]:
            if href.startswith(("mailto:", "tel:", "javascript:", "#", "data:")):
                continue
            try:
                url = normalize_url(href, base=base)
                if not scope.allows(url):
                    continue
                check_url(url, self.settings)
            except (PolicyViolation, ValueError):
                continue
            category = categorize(url, label)
            if category is None or category == PageCategory.HOMEPAGE:
                continue  # not a useful page type, or another language/home variant
            self._enqueue(job, url, category, depth=page.depth + 1)

    # ---- bookkeeping ---------------------------------------------------------------------------

    def _category_limit(self, category: PageCategory) -> int:
        return 1 if category == PageCategory.HOMEPAGE else self.settings.crawl_max_per_category

    @staticmethod
    def _key(url: str) -> str:
        """/about and /about/ are the same page for selection purposes."""
        base, sep, query = url.partition("?")
        return (base.rstrip("/") if base.count("/") > 3 else base) + sep + query

    def _enqueue(self, job: CrawlJob, url: str, category: PageCategory, depth: int) -> None:
        if self._key(url) in self._seen or job.pages_discovered >= self.settings.crawl_max_candidates:
            return
        self._seen.add(self._key(url))
        page = CrawlPage(
            crawl_job_id=job.id,
            url=url[:2048],
            category=category,
            depth=depth,
            priority=priority(url, category, depth),
        )
        self.session.add(page)
        job.pages_discovered += 1
        self._order += 1
        heapq.heappush(self._queue, _Queued(page.priority, self._order, page))

    def _blocked(self, job: CrawlJob, page: CrawlPage, reason: str) -> None:
        page.status = CrawlPageStatus.BLOCKED
        page.error = reason[:2000]
        job.pages_blocked += 1
        self._first_error = self._first_error or reason

    def _failed(self, job: CrawlJob, page: CrawlPage, reason: str) -> None:
        page.status = CrawlPageStatus.FAILED
        page.error = reason[:2000]
        job.pages_failed += 1
        self._first_error = self._first_error or reason

    def _skipped(self, job: CrawlJob, page: CrawlPage, reason: str) -> None:
        page.status = CrawlPageStatus.SKIPPED
        page.error = reason[:2000]

    def _cancel_requested(self, job: CrawlJob) -> bool:
        self.session.refresh(job, ["cancel_requested_at"])
        return job.cancel_requested_at is not None

    def _finish(self, job: CrawlJob, stop_reason: str | None) -> None:
        stored = job.pages_fetched
        problems = job.pages_failed + job.pages_blocked
        if stop_reason == "cancelled":
            job.status = CrawlJobStatus.CANCELLED
        elif stored == 0:
            job.status = CrawlJobStatus.FAILED
            job.error_message = self._first_error or "No page could be fetched"
        elif problems or stop_reason:
            job.status = CrawlJobStatus.PARTIAL
            job.error_message = stop_reason.capitalize() if stop_reason else f"{problems} page(s) could not be fetched"
        else:
            job.status = CrawlJobStatus.COMPLETED
        job.finished_at = utcnow()
