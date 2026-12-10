"""Crawler safety rules, page selection, robots.txt and blocked-page detection (no network)."""

import ipaddress
import socket

import httpx
import pytest

from app.core.config import Settings
from app.crawler.detection import detect_block
from app.crawler.links import categorize, priority
from app.crawler.policy import CrawlScope, PolicyViolation, check_ip, check_url, normalize_url, resolve_public
from app.crawler.ratelimit import LocalDomainRateLimiter
from app.crawler.robots import RobotsCache, parse_robots
from app.models.enums import PageCategory

S = Settings(database_url="sqlite://")


# ---- URLs ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("HTTPS://WWW.Acme.COM:443/About/", "https://www.acme.com/About/"),
        ("https://acme.com/about", "https://acme.com/about"),
        ("http://acme.com:80", "http://acme.com/"),
        ("https://acme.com/a//b/?utm_source=x&b=2&a=1#team", "https://acme.com/a/b/?a=1&b=2"),
        ("https://Bücher.de/", "https://xn--bcher-kva.de/"),
    ],
)
def test_normalize_url(raw: str, expected: str) -> None:
    assert normalize_url(raw) == expected


def test_normalize_relative_links() -> None:
    assert normalize_url("../careers", base="https://acme.com/about/team") == "https://acme.com/careers"
    assert normalize_url("/contact?ref=nav", base="https://acme.com/") == "https://acme.com/contact"


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("ftp://acme.com/", "Only http and https"),
        ("file:///etc/passwd", "Only http and https"),
        ("https://user:pw@acme.com/", "credentials"),
        ("https://acme.com:8443/", "Port 8443"),
        ("https://acme.com/brochure.PDF", "File type .pdf"),
        ("https://acme.com/wp-login.php", "Login"),
        ("https://acme.com/en/account/settings", "Login"),
        ("https://acme.com/cart", "Login"),
        ("https://www.linkedin.com/company/acme", "denylist"),
        ("http://localhost/", "not allowed"),
        ("http://metadata.google.internal/computeMetadata/v1/", "not allowed"),
        ("http://169.254.169.254/latest/meta-data/", "metadata"),
        ("http://10.0.0.5/", "not a public"),
        ("http://[::1]/", "not a public"),
    ],
)
def test_check_url_rejects(url: str, message: str) -> None:
    with pytest.raises(PolicyViolation, match=message):
        check_url(url, S)


def test_check_url_accepts_normal_pages() -> None:
    for url in ("https://acme.com/", "https://acme.com/about-us", "http://acme.com/products/widgets.html"):
        check_url(url, S)


def test_allowlist_restricts_and_denylist_extends() -> None:
    settings = Settings(
        database_url="sqlite://", crawl_domain_allowlist="acme.com", crawl_domain_denylist_extra="evil.com"
    )
    check_url("https://shop.acme.com/", settings)
    with pytest.raises(PolicyViolation, match="allowlist"):
        check_url("https://other.com/", settings)
    with pytest.raises(PolicyViolation, match="denylist"):
        check_url("https://evil.com/", Settings(database_url="sqlite://", crawl_domain_denylist_extra="evil.com"))
    assert "linkedin.com" in settings.crawl_denylist  # built-in list always applies


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "::1",
        "fe80::1",
        "fd00:ec2::254",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "2002:7f00:1::1",
        "100.100.100.200",
    ],
)
def test_non_public_addresses_blocked(ip: str) -> None:
    with pytest.raises(PolicyViolation):
        check_ip(ipaddress.ip_address(ip), S)


def test_public_addresses_allowed() -> None:
    for ip in ("8.8.8.8", "93.184.215.14", "2606:4700:4700::1111"):
        check_ip(ipaddress.ip_address(ip), S)


def test_metadata_blocked_even_when_private_networks_allowed() -> None:
    permissive = Settings(database_url="sqlite://", crawl_allow_private_networks=True)
    check_ip(ipaddress.ip_address("10.0.0.1"), permissive)
    with pytest.raises(PolicyViolation, match="metadata"):
        check_ip(ipaddress.ip_address("169.254.169.254"), permissive)


def test_resolution_refuses_if_any_address_is_private(monkeypatch) -> None:
    def fake_getaddrinfo(host, port, type=0):  # noqa: A002, ANN001
        table = {
            "good.example": ["93.184.215.14"],
            "rebind.example": ["93.184.215.14", "127.0.0.1"],
            "inside.example": ["10.0.0.7"],
        }
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in table[host]]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    assert resolve_public("good.example", 443, S) == ["93.184.215.14"]
    for host in ("rebind.example", "inside.example"):
        with pytest.raises(PolicyViolation):
            resolve_public(host, 443, S)


def test_scope_is_company_domains_and_subdomains() -> None:
    scope = CrawlScope(("acme.com", "acme.de"))
    assert scope.allows("https://www.acme.com/x") and scope.allows("https://careers.acme.com/")
    assert scope.allows("https://acme.de/")
    assert not scope.allows("https://acme.com.evil.net/") and not scope.allows("https://notacme.com/")


# ---- page selection -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "text", "expected"),
    [
        ("https://acme.com/", "", PageCategory.HOMEPAGE),
        ("https://acme.com/en/", "", PageCategory.HOMEPAGE),
        ("https://acme.com/about-us", "", PageCategory.ABOUT),
        ("https://acme.com/de/ueber-uns", "", PageCategory.ABOUT),
        ("https://acme.com/what-we-do", "", PageCategory.SERVICES),
        ("https://acme.com/produkte/pumpen", "", PageCategory.PRODUCTS),
        ("https://acme.com/solutions/cold-chain", "", PageCategory.SOLUTIONS),
        ("https://acme.com/industries", "", PageCategory.INDUSTRIES),
        ("https://acme.com/karriere", "", PageCategory.CAREERS),
        ("https://acme.com/newsroom/2026/expansion", "", PageCategory.NEWS),
        ("https://acme.com/kontakt", "", PageCategory.CONTACT),
        ("https://acme.com/p/123", "Our products", PageCategory.PRODUCTS),
        ("https://acme.com/privacy-policy", "Privacy", None),
        ("https://acme.com/blog/how-to-cook", "", PageCategory.NEWS),
    ],
)
def test_categorize(url: str, text: str, expected: PageCategory | None) -> None:
    assert categorize(url, text) == expected


def test_priority_follows_required_order_then_shallow_pages() -> None:
    urls = {
        PageCategory.CONTACT: "https://acme.com/contact",
        PageCategory.ABOUT: "https://acme.com/about",
        PageCategory.NEWS: "https://acme.com/news",
        PageCategory.PRODUCTS: "https://acme.com/products",
        PageCategory.CAREERS: "https://acme.com/careers",
        PageCategory.INDUSTRIES: "https://acme.com/industries",
        PageCategory.SOLUTIONS: "https://acme.com/solutions",
    }
    ordered = sorted(urls, key=lambda c: priority(urls[c], c, 1))
    assert ordered == [
        PageCategory.ABOUT,
        PageCategory.PRODUCTS,
        PageCategory.SOLUTIONS,
        PageCategory.INDUSTRIES,
        PageCategory.CAREERS,
        PageCategory.NEWS,
        PageCategory.CONTACT,
    ]
    assert priority("https://acme.com/products", PageCategory.PRODUCTS, 1) < priority(
        "https://acme.com/products/a/b/c", PageCategory.PRODUCTS, 2
    )


# ---- robots.txt -----------------------------------------------------------------------------


def test_robots_rules() -> None:
    rules = parse_robots(
        "User-agent: *\nDisallow: /private\nCrawl-delay: 5\n\nUser-agent: NexoraResearchBot\nDisallow: /no-bots\n"
    )
    ua = "NexoraResearchBot/0.1"
    assert rules.allows("https://acme.com/about", ua)
    assert not rules.allows("https://acme.com/no-bots/x", ua)
    assert rules.allows("https://acme.com/private", ua)  # our own group overrides "*"
    assert not rules.allows("https://acme.com/private", "OtherBot")
    assert rules.crawl_delay("OtherBot") == 5


@pytest.mark.parametrize(
    ("response", "allowed"),
    [
        (httpx.Response(404), True),
        (httpx.Response(200, text="User-agent: *\nDisallow: /\n"), False),
        (httpx.Response(503), False),
    ],
)
def test_robots_fetch_outcomes(response: httpx.Response, allowed: bool) -> None:
    cache = RobotsCache(None, "NexoraResearchBot/0.1", 5)
    cache._client = httpx.Client(transport=httpx.MockTransport(lambda request: response))
    assert cache.rules_for("https://acme.com/about").allows("https://acme.com/about", "NexoraResearchBot") is allowed


def test_robots_unreachable_means_do_not_crawl() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    cache = RobotsCache(None, "NexoraResearchBot/0.1", 5)
    cache._client = httpx.Client(transport=httpx.MockTransport(boom))
    assert not cache.rules_for("https://acme.com/").allows("https://acme.com/", "NexoraResearchBot")


# ---- blocked pages and politeness ------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "title", "html", "text", "reason"),
    [
        (401, "", "", "", "login"),
        (403, "Just a moment...", "", "", "CAPTCHA"),
        (200, "Home", '<div class="g-recaptcha" data-sitekey="x"></div>', "x", "CAPTCHA"),
        (200, "Sign in", '<form><input type="password" name="p"></form>', "Sign in to continue", "login"),
        (200, "Article", "<p>...</p>", "Subscribe to continue reading this story", "paywall"),
        (403, "Forbidden", "", "", "refused"),
    ],
)
def test_detect_block(status, title, html, text, reason) -> None:  # noqa: ANN001
    assert reason.lower() in (detect_block(status, title, html, text) or "").lower()


def test_normal_page_not_blocked() -> None:
    html = '<html><body><h1>Acme</h1><a href="/login">Customer login</a></body></html>'
    assert detect_block(200, "Acme - Home", html, "Acme makes pumps for industrial customers. " * 50) is None


def test_local_rate_limiter_spaces_requests() -> None:
    limiter = LocalDomainRateLimiter()
    assert limiter.wait("acme.com", 0.2) == 0
    assert limiter.wait("acme.com", 0.2) > 0.1
    assert limiter.wait("other.com", 0.2) == 0


def test_links_come_from_navigation_header_and_footer_too() -> None:
    from app.crawler.html_links import extract_links

    html = """<html><header><nav><a href="/about/">About <b>us</b></a>
    <a href="/jobs/" aria-label="Careers">💼</a></nav></header>
    <main><p>Text <a href='/products'>our products</a></p><a>no href</a></main>
    <footer><a href="/contact">Contact</a><a href="mailto:x@acme.com">Mail</a></footer>"""
    assert extract_links(html) == [
        ("/about/", "About us"),
        ("/jobs/", "Careers 💼"),
        ("/products", "our products"),
        ("/contact", "Contact"),
        ("mailto:x@acme.com", "Mail"),
    ]
    assert len(extract_links(html, limit=2)) == 2
    assert extract_links("<a href='/x'>unclosed <div") == []  # malformed: nothing invented
