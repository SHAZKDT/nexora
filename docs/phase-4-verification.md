# Phase 4 verification

Run on 2026-12-10 against the development stack (PostgreSQL 16, Redis, `crawl_worker` with Crawl4AI 0.9.6 and
Chromium, `CRAWL_CONCURRENCY=2`). Test companies are named "E2E …".

## Acceptance criteria

| Criterion | How it was checked | Result |
|-----------|--------------------|--------|
| Crawling works for permitted company websites | www.python.org (robots.txt allows crawling): 11 pages stored — home, about, downloads, jobs (careers), blogs, events, newsletter, job types/categories — all HTTP 200, first attempt. books.toscrape.com (a public scraping sandbox): completed | Pass |
| JavaScript-rendered pages | quotes.toscrape.com/js/ builds its quotes in the browser; the stored text contains them ("…by Albert Einstein") | Pass |
| Multiple crawl jobs run asynchronously | Four crawls started at once; two ran in parallel (two worker processes) and the others queued, all reaching a final state | Pass |
| A failure in one company does not stop others | In the same batch, two crawls failed (blocked by the network guard) while the other two completed; a unit test also makes one job crash and checks the next job still completes | Pass |

## Security checks (live)

| Check | Result |
|-------|--------|
| `localtest.me` (public DNS name resolving to 127.0.0.1) | Failed with "Blocked by network policy: Address 127.0.0.1 is not a public internet address"; no page fetched |
| `169.254.169.254.nip.io` (resolves to the cloud metadata address) | Failed with "Blocked by network policy: Address 169.254.169.254 is a cloud metadata endpoint" |
| Chromium background traffic | The guard refused Chromium's own calls to `clients2.google.com` / `www.google.com` (denylisted) |
| Cancellation | A running python.org crawl was cancelled after its first page: it stopped after the page in progress; 24 remaining pages marked skipped; status `cancelled` |
| robots.txt | Checked before every crawl; `robots_allowed` recorded on the job |

## Automated tests

213 backend tests pass on PostgreSQL in Docker (ruff lint and format clean), including:

- URL normalization, scope, ports, file types, login/cart/search paths, allow/deny lists, every non-public address
  class (private, loopback, link-local, CGNAT, multicast, IPv4-mapped and 6to4 IPv6, metadata), and refusing a host
  when any of its DNS answers is private;
- the guard proxy over real sockets: loopback, metadata, DNS-rebinding and wrong-port connections refused; allowed
  traffic proxied; downloads capped; CONNECT tunnels working;
- the engine with a scripted fetcher: breadth-first page choice in the required order, best page per kind wins,
  page limits, trailing-slash variants, retries for transient errors only, robots.txt blocks, CAPTCHA/login/paywall
  detection without retries, off-scope redirects, non-HTML/oversized/empty pages skipped, content-hash
  de-duplication across crawls, cancellation, and final status (`completed`, `partial`, `failed`, `cancelled`);
- the APIs: start (no website → 409, already running → 409), list/filter, detail, cancel (queued and running),
  queue outage, sources list and viewer, 404s; website discovery status; the discovery service with no provider and
  with a fake provider (unverified candidates only, denylisted results dropped).

Migration `54a56722817d` was upgraded from Phase 3 data (discovery status backfilled, crawl status constraint
replaced), checked with `alembic check`, downgraded and upgraded again. Frontend type check and production build
pass; production images build.

## Problems found during live runs and fixed

1. **Navigation links were invisible to the crawler.** Removing navigation/header/footer for clean text also
   removed them from Crawl4AI's link list, so About/Careers/Contact were missed. Links now come from the full HTML.
2. **Per-kind cap applied too early.** The first three "about" links in page order used up the quota. The cap now
   applies when pages are picked, so the best-ranked page of each kind wins.
3. **Every page redirected.** Removing trailing slashes made python.org answer each request with a 301. Slashes are
   kept, and the final HTTP status is recorded.
4. **JavaScript was off.** Crawl4AI's `text_mode` adds `--disable-javascript`. It is no longer used; images and
   fonts are disabled with Chromium flags instead.
5. **Hidden text was stored.** CSS-hidden elements (e.g. "scripts did not run" notices) ended up in the text.
   Invisible elements are now excluded from the text (links inside them are still found).
6. **Empty pages.** Over-aggressive pruning produced empty text on list pages, and empty pages then looked like
   duplicates of each other. The crawler now falls back to the full page text and skips pages without text.
7. **Misleading block message.** A site blocked by the guard reported "robots.txt could not be fetched"; it now
   reports the network policy reason.

## Notes

- Development data: the test companies (names starting "E2E") and their crawls remain in the development
  database, including source documents from runs before fixes 4–6.
- No search provider exists, so automatic website discovery is not available; the interface and service are tested
  with a fake provider only.
- The crawl worker image is about 3 GB (Chromium and Crawl4AI's dependencies).
