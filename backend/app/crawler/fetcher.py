"""Fetching one page. The engine depends on the PageFetcher protocol; Crawl4AIFetcher renders pages
in headless Chromium (JavaScript-heavy sites work) with all traffic forced through the network guard.
"""

import os
from dataclasses import dataclass, field
from typing import Protocol

from app.core.config import Settings
from app.crawler.html_links import extract_links

# Crawl4AI writes a working folder in its base directory; keep it out of the source tree.
os.environ.setdefault("CRAWL4_AI_BASE_DIRECTORY", "/tmp/crawl4ai")
# litellm (a Crawl4AI dependency, unused here) must not download its price list on import.
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")


@dataclass
class FetchedPage:
    requested_url: str
    final_url: str
    status_code: int | None
    content_type: str | None
    html: str
    title: str
    text: str
    links: list[tuple[str, str]] = field(default_factory=list)  # (href, link text)


class FetchError(Exception):
    def __init__(self, message: str, *, transient: bool) -> None:
        super().__init__(message)
        self.transient = transient


class PageFetcher(Protocol):
    async def fetch(self, url: str) -> FetchedPage: ...


# Chromium switches: all traffic through the guard proxy (including localhost, which Chromium
# otherwise bypasses), no UDP side channels, no background or speculative requests.
_CHROMIUM_ARGS = [
    # No images or web fonts (saves bandwidth). Crawl4AI's text_mode is NOT used: it also turns
    # off JavaScript, which breaks JavaScript-rendered sites.
    "--blink-settings=imagesEnabled=false",
    "--disable-remote-fonts",
    "--proxy-bypass-list=<-loopback>",
    "--disable-quic",
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-domain-reliability",
    "--dns-prefetch-disable",
    "--no-pings",
    "--disable-sync",
]

# Marks elements the visitor cannot see (display:none / visibility:hidden, e.g. "JavaScript is
# off" notices or closed pop-ups) so they are left out of the stored text. The raw HTML keeps
# them, so links inside hidden dropdown menus are still discovered.
_MARK_HIDDEN_JS = (
    "document.querySelectorAll('body *').forEach(function (el) {"
    " var s = window.getComputedStyle(el);"
    " if (s.display === 'none' || s.visibility === 'hidden') { el.setAttribute('data-nx-hidden', '1'); }"
    "});"
)

_MIN_FIT_CHARS = 300

_TRANSIENT_MARKERS = (
    "timeout",
    "timed out",
    "err_timed_out",
    "err_connection_reset",
    "err_connection_closed",
    "err_empty_response",
)


class Crawl4AIFetcher:
    """Headless Chromium via Crawl4AI. Anti-bot evasion features (stealth, "magic", user simulation,
    navigator overrides, overlay/consent removal) are deliberately left off."""

    def __init__(self, settings: Settings, proxy_url: str) -> None:
        self.settings = settings
        self.proxy_url = proxy_url
        self._crawler = None
        self._run_config = None

    async def __aenter__(self) -> "Crawl4AIFetcher":
        from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig
        from crawl4ai.content_filter_strategy import PruningContentFilter
        from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

        browser = BrowserConfig(
            browser_type="chromium",
            headless=True,
            proxy_config={"server": self.proxy_url},
            user_agent=self.settings.crawl_user_agent,
            text_mode=False,  # would disable JavaScript; images are disabled via _CHROMIUM_ARGS
            light_mode=True,
            java_script_enabled=True,
            accept_downloads=False,
            ignore_https_errors=False,
            enable_stealth=False,
            extra_args=_CHROMIUM_ARGS,
            verbose=False,
        )
        self._run_config = CrawlerRunConfig(
            cache_mode=CacheMode.BYPASS,
            page_timeout=int(self.settings.crawl_page_timeout_seconds * 1000),
            wait_until="domcontentloaded",
            delay_before_return_html=1.0,  # let client-side rendering finish
            markdown_generator=DefaultMarkdownGenerator(
                content_filter=PruningContentFilter(threshold=0.45, threshold_type="dynamic"),
                options={"ignore_links": True, "ignore_images": True, "body_width": 0},
            ),
            excluded_tags=["nav", "footer", "header", "aside", "form", "script", "style", "noscript", "iframe", "svg"],
            js_code=_MARK_HIDDEN_JS,
            excluded_selector="[data-nx-hidden]",
            remove_forms=True,
            exclude_social_media_links=True,
            check_robots_txt=False,  # done by the engine, through the network guard
            magic=False,
            simulate_user=False,
            override_navigator=False,
            remove_overlay_elements=False,
            remove_consent_popups=False,
            process_iframes=False,
            scan_full_page=False,
            verbose=False,
            max_retries=0,  # retries are the engine's job
        )
        self._crawler = AsyncWebCrawler(config=browser)
        await self._crawler.start()
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._crawler is not None:
            await self._crawler.close()

    async def fetch(self, url: str) -> FetchedPage:
        assert self._crawler is not None and self._run_config is not None
        result = await self._crawler.arun(url, config=self._run_config)
        if not result.success:
            message = (result.error_message or "The page could not be loaded").strip().splitlines()[0][:500]
            transient = result.status_code in (429, 500, 502, 503, 504) or any(
                m in message.lower() for m in _TRANSIENT_MARKERS
            )
            raise FetchError(message, transient=transient)

        # Prefer the pruned main content; pruning can remove nearly everything on list-style pages,
        # so fall back to the full page text when it leaves too little.
        markdown = result.markdown
        fit = raw = ""
        if markdown is not None:
            fit = (getattr(markdown, "fit_markdown", "") or "").strip()
            raw = (getattr(markdown, "raw_markdown", "") or str(markdown)).strip()
        text = fit if len(fit) >= _MIN_FIT_CHARS or len(fit) >= len(raw) else raw
        # Links come from the full rendered HTML: the text clean-up above drops navigation, header
        # and footer, which is exactly where links to About, Careers and Contact usually are.
        links = extract_links(result.html or "", self.settings.crawl_max_links_considered)
        headers = {k.lower(): v for k, v in (result.response_headers or {}).items()}
        return FetchedPage(
            requested_url=url,
            final_url=result.redirected_url or result.url or url,
            # After a redirect, status_code is the redirect (e.g. 301); report the final page's status.
            status_code=getattr(result, "redirected_status_code", None) or result.status_code,
            content_type=headers.get("content-type"),
            html=result.html or "",
            title=((result.metadata or {}).get("title") or "").strip()[:1000],
            text=text,
            links=links,
        )
