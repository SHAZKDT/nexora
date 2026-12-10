"""CrawlEngine with a scripted fetcher: page choice, limits, retries, de-duplication, blocking,
cancellation and final status."""

import asyncio
from collections.abc import Callable

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.crawler.engine import CrawlEngine
from app.crawler.fetcher import FetchedPage, FetchError
from app.crawler.robots import RobotsRules, parse_robots
from app.models import Company, CrawlJob, CrawlPage, SourceDocument

SITE = "https://acme.com/"


def page(url: str, text: str = "", links: list[tuple[str, str]] | None = None, **kw: object) -> FetchedPage:
    return FetchedPage(
        requested_url=url,
        final_url=kw.pop("final_url", url),
        status_code=kw.pop("status_code", 200),
        content_type=kw.pop("content_type", "text/html; charset=utf-8"),
        html=kw.pop("html", f"<html><body>{text}</body></html>"),
        title=kw.pop("title", url.rsplit("/", 1)[-1] or "Home"),
        text=text or f"Unique text for {url}. " * 5,
        links=links or [],
    )


HOME_LINKS = [
    ("/contact", "Contact"),
    ("/about-us", "About us"),
    ("/products", "Products"),
    ("/careers", "Careers"),
    ("/news", "News"),
    ("/privacy", "Privacy"),  # not a useful page type
    ("/login", "Customer login"),  # never opened
    ("/brochure.pdf", "Brochure"),  # not a web page
    ("https://partner.example/about", "Partner"),  # other company's site
    ("/en/", "English"),  # home page variant
    ("mailto:hi@acme.com", "Mail"),
]


class ScriptedFetcher:
    def __init__(self, pages: dict[str, FetchedPage | list[FetchedPage | Exception] | Exception]) -> None:
        self.pages = pages
        self.calls: list[str] = []
        self.on_fetch: Callable[[str], None] | None = None

    async def fetch(self, url: str) -> FetchedPage:
        self.calls.append(url)
        if self.on_fetch:
            self.on_fetch(url)
        result = self.pages.get(url, FetchError("net::ERR_NAME_NOT_RESOLVED", transient=False))
        if isinstance(result, list):
            result = result.pop(0) if len(result) > 1 else result[0]
        if isinstance(result, Exception):
            raise result
        return result


class StubRobots:
    def __init__(self, rules: RobotsRules | None = None) -> None:
        self.rules = rules or RobotsRules(None, note="no robots.txt (404)")

    def rules_for(self, url: str) -> RobotsRules:
        return self.rules


class NoWait:
    def wait(self, domain: str, interval_seconds: float) -> float:
        return 0.0


def settings(**kw: object) -> Settings:
    return Settings(database_url="sqlite://", crawl_retry_backoff_seconds=0, **kw)


@pytest.fixture
def make_job(db_session):
    def make(domains=("acme.com",), start=SITE) -> CrawlJob:  # noqa: ANN001
        company = Company(company_name="Acme", normalized_name="acme", website=start, primary_domain=domains[0])
        db_session.add(company)
        db_session.flush()
        job = CrawlJob(company_id=company.id, start_url=start, scope_domains=list(domains), status="running")
        db_session.add(job)
        db_session.commit()
        return job

    return make


def run(db_session, job, fetcher, robots=None, blocked=None, **kw) -> CrawlJob:  # noqa: ANN001
    engine = CrawlEngine(db_session, settings(**kw), fetcher, robots or StubRobots(), NoWait(), blocked)
    asyncio.run(engine.run(job))
    db_session.refresh(job)
    return job


def pages_by_url(db_session, job) -> dict[str, CrawlPage]:  # noqa: ANN001
    return {p.url: p for p in db_session.scalars(select(CrawlPage).where(CrawlPage.crawl_job_id == job.id))}


def test_crawls_useful_pages_in_priority_order_within_budget(db_session, make_job) -> None:
    job = make_job()
    fetcher = ScriptedFetcher(
        {
            SITE: page(SITE, links=HOME_LINKS),
            "https://acme.com/about-us": page("https://acme.com/about-us", links=[("/about-us/history", "History")]),
            "https://acme.com/products": page("https://acme.com/products"),
            "https://acme.com/careers": page("https://acme.com/careers"),
        }
    )
    job = run(db_session, job, fetcher, crawl_max_pages=4)
    # Breadth first in category order: main pages before the deeper /about-us/history.
    assert fetcher.calls == [SITE, "https://acme.com/about-us", "https://acme.com/products", "https://acme.com/careers"]
    pages = pages_by_url(db_session, job)
    assert set(pages) == {
        SITE,
        "https://acme.com/about-us",
        "https://acme.com/products",
        "https://acme.com/careers",
        "https://acme.com/news",
        "https://acme.com/contact",
        "https://acme.com/about-us/history",
    }  # privacy, login, pdf, partner site, /en/ and mailto were never queued
    for skipped in ("https://acme.com/news", "https://acme.com/contact", "https://acme.com/about-us/history"):
        assert pages[skipped].status == "skipped" and "page limit" in pages[skipped].error
    assert job.status == "completed" and job.pages_discovered == 7
    assert (job.pages_fetched, job.pages_failed, job.robots_allowed) == (4, 0, True)

    docs = db_session.scalars(select(SourceDocument).where(SourceDocument.crawl_job_id == job.id)).all()
    assert len(docs) == 4
    about = next(d for d in docs if d.source_url.endswith("about-us"))
    assert about.content_hash and about.fetched_at and about.crawl_status == "fetched"
    assert about.evidence_metadata["category"] == "about" and about.evidence_metadata["depth"] == 1


def test_best_page_of_a_kind_wins_regardless_of_link_order(db_session, make_job) -> None:
    job = make_job()
    links = [("/about/team", "Team"), ("/about/history", "History"), ("/about/board", "Board"), ("/about/", "About")]
    fetcher = ScriptedFetcher(
        {SITE: page(SITE, links=links), "https://acme.com/about/": page("https://acme.com/about/")}
    )
    job = run(db_session, job, fetcher, crawl_max_per_category=1)
    assert fetcher.calls == [SITE, "https://acme.com/about/"]
    statuses = {u: p.status for u, p in pages_by_url(db_session, job).items()}
    assert [statuses[f"https://acme.com/about/{x}"] for x in ("team", "history", "board")] == ["skipped"] * 3
    assert job.status == "completed"


def test_completed_when_every_page_works(db_session, make_job) -> None:
    job = make_job()
    fetcher = ScriptedFetcher(
        {SITE: page(SITE, links=[("/about", "About")]), "https://acme.com/about": page("https://acme.com/about")}
    )
    job = run(db_session, job, fetcher)
    assert job.status == "completed" and job.error_message is None and job.finished_at


def test_partial_when_some_pages_fail(db_session, make_job) -> None:
    job = make_job()
    fetcher = ScriptedFetcher(
        {
            SITE: page(SITE, links=[("/about", "About"), ("/products", "Products")]),
            "https://acme.com/about": page("https://acme.com/about"),
            "https://acme.com/products": page("https://acme.com/products", status_code=404),
        }
    )
    job = run(db_session, job, fetcher)
    assert job.status == "partial" and job.pages_failed == 1 and "1 page(s)" in job.error_message
    assert pages_by_url(db_session, job)["https://acme.com/products"].error == "HTTP 404"


def test_duplicate_content_is_stored_once_and_recrawls_add_nothing(db_session, make_job) -> None:
    job = make_job()
    same = "Acme makes pumps. " * 20
    pages = {
        SITE: page(SITE, text=same, links=[("/about", "About"), ("/company", "Company")]),
        "https://acme.com/about": page("https://acme.com/about", text="About Acme. " * 20),
        "https://acme.com/company": page(
            "https://acme.com/company", text="  About   Acme. " * 20
        ),  # same after cleanup
    }
    job = run(db_session, job, ScriptedFetcher(dict(pages)))
    statuses = {u: p.status for u, p in pages_by_url(db_session, job).items()}
    assert sorted(statuses.values()) == ["duplicate", "fetched", "fetched"]
    assert job.status == "completed" and job.pages_fetched == 3

    second = CrawlJob(company_id=job.company_id, start_url=SITE, scope_domains=["acme.com"], status="running")
    db_session.add(second)
    db_session.commit()
    second = run(db_session, second, ScriptedFetcher(dict(pages)))
    assert {p.status for p in pages_by_url(db_session, second).values()} == {"duplicate"}
    assert db_session.query(SourceDocument).count() == 2


def test_transient_errors_are_retried(db_session, make_job) -> None:
    job = make_job()
    flaky = [FetchError("net::ERR_TIMED_OUT", transient=True), page(SITE, status_code=503), page(SITE)]
    fetcher = ScriptedFetcher({SITE: flaky})
    job = run(db_session, job, fetcher, crawl_page_retries=2)
    assert fetcher.calls == [SITE, SITE, SITE]
    assert pages_by_url(db_session, job)[SITE].attempts == 3 and job.status == "completed"


def test_permanent_errors_are_not_retried_and_fail_the_job(db_session, make_job) -> None:
    job = make_job()
    fetcher = ScriptedFetcher({SITE: FetchError("net::ERR_NAME_NOT_RESOLVED", transient=False)})
    job = run(db_session, job, fetcher, crawl_page_retries=2)
    assert fetcher.calls == [SITE]
    assert job.status == "failed" and "ERR_NAME_NOT_RESOLVED" in job.error_message


def test_robots_disallow_blocks_everything(db_session, make_job) -> None:
    job = make_job()
    fetcher = ScriptedFetcher({SITE: page(SITE)})
    job = run(db_session, job, fetcher, robots=StubRobots(parse_robots("User-agent: *\nDisallow: /\n")))
    assert fetcher.calls == []
    assert job.status == "failed" and job.robots_allowed is False and "robots.txt" in job.error_message
    assert pages_by_url(db_session, job)[SITE].status == "blocked"


def test_captcha_is_recorded_not_bypassed(db_session, make_job) -> None:
    job = make_job()
    challenge = page(SITE, status_code=403, title="Just a moment...", html="<div class=cf-chl-widget></div>")
    fetcher = ScriptedFetcher({SITE: challenge})
    job = run(db_session, job, fetcher)
    assert fetcher.calls == [SITE]  # one look, no retries or workarounds
    assert job.status == "failed" and "CAPTCHA" in job.error_message and job.pages_blocked == 1


def test_redirect_outside_company_domains_is_not_followed(db_session, make_job) -> None:
    job = make_job()
    fetcher = ScriptedFetcher({SITE: page(SITE, final_url="https://parked-domain.example/")})
    job = run(db_session, job, fetcher)
    assert job.status == "failed" and "parked-domain.example" in job.error_message
    assert db_session.query(SourceDocument).count() == 0


def test_unreachable_robots_txt_due_to_network_policy_names_the_real_reason(db_session, make_job) -> None:
    job = make_job()
    fetcher = ScriptedFetcher({SITE: page(SITE)})
    robots = StubRobots(RobotsRules(None, disallow_all=True, note="robots.txt could not be fetched"))
    job = run(
        db_session,
        job,
        fetcher,
        robots=robots,
        blocked=lambda host: "Address 127.0.0.1 is not a public internet address",
    )
    assert fetcher.calls == []
    assert (
        job.status == "failed"
        and job.error_message == "Blocked by network policy: Address 127.0.0.1 is not a public internet address"
    )


def test_network_guard_blocks_are_reported(db_session, make_job) -> None:
    job = make_job()
    fetcher = ScriptedFetcher({SITE: FetchError("net::ERR_TUNNEL_CONNECTION_FAILED", transient=False)})
    job = run(db_session, job, fetcher, blocked=lambda host: "Address 10.0.0.5 is not a public internet address")
    assert job.status == "failed" and job.error_message.startswith("Blocked by network policy")


def test_non_html_and_oversized_pages_are_skipped(db_session, make_job) -> None:
    job = make_job()
    fetcher = ScriptedFetcher(
        {
            SITE: page(SITE, links=[("/about", "About"), ("/products", "Products")]),
            "https://acme.com/about": page("https://acme.com/about", content_type="application/octet-stream"),
            "https://acme.com/products": page("https://acme.com/products", html="x" * 200_000),
        }
    )
    job = run(db_session, job, fetcher, crawl_max_page_bytes=100_000)
    statuses = {u: p.status for u, p in pages_by_url(db_session, job).items()}
    assert statuses["https://acme.com/about"] == "skipped" and statuses["https://acme.com/products"] == "skipped"
    assert job.status == "completed"  # skipping is not a failure


def test_cancellation_stops_before_the_next_page(db_session, make_job) -> None:
    from app.db.base import utcnow

    job = make_job()
    fetcher = ScriptedFetcher(
        {
            SITE: page(SITE, links=[("/about", "About"), ("/products", "Products")]),
            "https://acme.com/about": page("https://acme.com/about"),
        }
    )

    def cancel_after_home(url: str) -> None:
        if url == SITE:
            job.cancel_requested_at = utcnow()
            db_session.commit()

    fetcher.on_fetch = cancel_after_home
    job = run(db_session, job, fetcher)
    assert fetcher.calls == [SITE] and job.status == "cancelled"
    assert {p.status for u, p in pages_by_url(db_session, job).items() if u != SITE} == {"skipped"}


def test_extracted_text_is_cleaned_and_capped(db_session, make_job) -> None:
    job = make_job()
    noisy = "Line   one\t\twith  spaces\r\n\n\n\n\nLine two " + "z" * 5000
    job = run(db_session, job, ScriptedFetcher({SITE: page(SITE, text=noisy)}), crawl_max_text_chars=1000)
    doc = db_session.scalars(select(SourceDocument)).one()
    assert doc.extracted_text.startswith("Line one with spaces\n\nLine two")
    assert len(doc.extracted_text) == 1000


def test_trailing_slash_variants_are_one_page(db_session, make_job) -> None:
    job = make_job()
    links = [("/about", "About"), ("/about/", "About us"), ("/about?", "About")]
    fetcher = ScriptedFetcher({SITE: page(SITE, links=links), "https://acme.com/about": page("https://acme.com/about")})
    job = run(db_session, job, fetcher)
    assert fetcher.calls == [SITE, "https://acme.com/about"] and job.pages_discovered == 2


def test_pages_without_readable_text_are_skipped_not_stored(db_session, make_job) -> None:
    job = make_job()
    fetcher = ScriptedFetcher(
        {
            SITE: page(SITE, links=[("/careers/types", "Job types"), ("/careers/list", "Jobs")]),
            "https://acme.com/careers/types": page("https://acme.com/careers/types", text="   \n "),
            "https://acme.com/careers/list": page("https://acme.com/careers/list", text="\t"),
        }
    )
    job = run(db_session, job, fetcher)
    pages = pages_by_url(db_session, job)
    for url in ("https://acme.com/careers/types", "https://acme.com/careers/list"):
        assert pages[url].status == "skipped" and pages[url].error == "No readable text on the page"
    assert db_session.query(SourceDocument).count() == 1  # only the home page; empty pages are not duplicates
