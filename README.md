# Nexora — B2B Sales Intelligence & Opportunity Discovery

Nexora automates repetitive sales research: import companies, find and crawl their public websites,
understand what they do, score them against your Ideal Customer Profile, and surface evidence-backed
opportunities to salespeople. All AI runs on **local open-weight models** through Ollama; no paid LLM API
is required.

The platform is built **phase by phase**; each phase is completed and tested before the next starts.

| Phase | Scope | Status |
|------:|-------|--------|
| 1 | **Foundation** — Docker stack, FastAPI, PostgreSQL + Alembic, Redis, Celery, Ollama, storage volumes, Next.js shell | ✅ Done ([verification](docs/phase-1-verification.md)) |
| 2 | **Database design & company management** — all 15 entities, company CRUD API, duplicate detection, normalization | ✅ Done ([data model](docs/data-model.md), [verification](docs/phase-2-verification.md)) |
| 3 | **Excel and CSV import** — upload, preview, column mapping, background import, duplicate warnings, error report | ✅ Done ([verification](docs/phase-3-verification.md)) |
| 4 | **Website discovery and crawling** — search connector interface, guarded headless-browser crawler, crawl jobs, source documents | ✅ Done ([verification](docs/phase-4-verification.md)) |
| 5 | **Local AI company research** — Ollama via a provider abstraction, structured and validated research, verified evidence, research jobs | ✅ Done ([verification](docs/phase-5-verification.md)) |
| 6 | **ICP configuration and lead qualification** — versioned ICP, product catalogue, deterministic 8-category scoring, explanations, recalculation | ✅ Done ([verification](docs/phase-6-verification.md)) |
| 7 | **Sales opportunity discovery** — product catalogue, evidence-cited AI hypotheses, Python checks/scoring/dedup, review workflow | ✅ Done ([verification](docs/phase-7-verification.md)) |
| 8 | **Salesperson dashboard** — sign-in with roles, dashboard, company list with status filters and bulk actions, jobs, settings and user management | ✅ Done ([verification](docs/phase-8-verification.md)) |

## Repository layout

```
backend/            FastAPI app, Celery tasks, Alembic migrations, tests, Dockerfile
frontend/           Next.js + TypeScript + Tailwind app, Dockerfile
docker/             Service configuration: postgres/init (creates the test DB), ollama/init-model.sh
scripts/            verify-stack.sh: checks a running stack against the Phase 1 acceptance criteria
docs/               Architecture notes and phase verification records
storage/            uploads/ and research/ for running the backend outside Docker (Docker uses volumes)
docker-compose.yml           Base, production-like stack
docker-compose.override.yml  Development overrides (hot reload, API port), applied automatically
docker-compose.gpu.yml       Optional NVIDIA GPU for Ollama
.env.example        All configuration, with defaults
```

Architecture, networks and volumes are described in [docs/architecture.md](docs/architecture.md).

## Getting started

Requirements: Docker with Compose v2. For `qwen3:8b` in Docker allow ~6 GB of disk and memory for the model
(an NVIDIA GPU is optional).

1. Create your configuration and set a real database password (letters and digits) in **both**
   `POSTGRES_PASSWORD` and `DATABASE_URL`:

   ```powershell
   Copy-Item .env.example .env
   ```

2. Choose where Ollama runs with `USE_DOCKER_OLLAMA` (see below).

3. Start everything:

   ```powershell
   docker compose up --build
   ```

   Add `-d` to run in the background. Migrations run automatically when the backend starts.

4. Create the first administrator (there is no default account or password; you are asked for one):

   ```powershell
   docker compose exec backend python -m app.cli create-user --email you@example.com --name "Your Name" --role admin
   ```

   Then open the app at http://localhost:3000 (or the `FRONTEND_PORT` you set) and sign in. Add colleagues
   under *Settings → Users*. In development the API docs are at http://localhost:8000/docs.

5. Check that everything works:

   ```powershell
   bash scripts/verify-stack.sh
   ```

   This checks containers, frontend, backend health, PostgreSQL, Redis, a Celery test task, Ollama and file
   storage, then stops and starts the stack to confirm data persists (use `--skip-restart` to skip that part).
   It needs a bash shell: Git Bash or WSL on Windows.

### Where Ollama runs: `USE_DOCKER_OLLAMA`

| Value | What happens | You need to |
|-------|--------------|-------------|
| `y` (default) | The `ollama` service runs in Docker, reachable only inside the stack. The one-shot `ollama-init` job downloads `OLLAMA_MODEL` into the `ollama_models` volume **only if it is not already there**; restarts never download again. | Nothing |
| `n` | No Ollama container. The backend and worker call Ollama installed on this computer at `http://host.docker.internal:11434`. | Keep the Ollama app running and pull the model there: `ollama pull <OLLAMA_MODEL>` |

- Set `OLLAMA_BASE_URL` to match: `http://ollama:11434` for `y`, `http://host.docker.internal:11434` (or empty) for `n`.
- Keep `COMPOSE_PROFILES=ollama-y` in `.env` unchanged: it is what lets the flag switch the Ollama services on and off.
- After changing the flag run `docker compose up -d`; when switching from `y` to `n` also run
  `docker compose rm -sf ollama` (models stay in the volume).

Download or check the model by hand (Docker mode):

```powershell
docker compose run --rm ollama-init
```

### Production-style run

The override file (hot reload, API port, dev tools) is applied automatically. To run without it:

```powershell
docker compose -f docker-compose.yml up -d --build
```

Set `ENVIRONMENT=production` in `.env`. Production refuses to start while `DATABASE_URL` still contains the
example password `change_me`, and disables `/docs`.

With an NVIDIA GPU and the NVIDIA Container Toolkit:

```powershell
docker compose -f docker-compose.yml -f docker-compose.override.yml -f docker-compose.gpu.yml up -d
```

## Configuration

All settings come from environment variables; [.env.example](.env.example) lists them with defaults.

| Variable | Default | Meaning |
|----------|---------|---------|
| `POSTGRES_DB` / `POSTGRES_USER` | `sales_intelligence` / `sales_user` | Database name and user |
| `POSTGRES_PASSWORD` | `change_me` | Database password: replace it |
| `DATABASE_URL` | built from the three above | SQLAlchemy URL; must match them |
| `REDIS_URL` | `redis://redis:6379/0` | Redis (Celery uses db 0 as broker, db 1 for results) |
| `AI_PROVIDER` | `ollama` | Local inference runtime |
| `USE_DOCKER_OLLAMA` | `y` | `y`: Ollama in Docker. `n`: Ollama installed on this computer |
| `OLLAMA_BASE_URL` | `http://ollama:11434` | Ollama address (empty = picked from `USE_DOCKER_OLLAMA`) |
| `OLLAMA_MODEL` | `qwen3.5:9b` | Model used for research (any model pulled into Ollama) |
| `AI_TIMEOUT` | `300` | Seconds per model call. Raise it without a GPU (see below) |
| `AI_TEMPERATURE` / `AI_KEEP_ALIVE` | `0.1` / `30m` | Sampling temperature; how long Ollama keeps the model loaded |
| `AI_CONTEXT_TOKENS` / `AI_MAX_OUTPUT_TOKENS` | `8192` / `2048` | Context window and output cap per call |
| `AI_MAX_INPUT_CHARS` / `AI_MAX_CHARS_PER_SOURCE` | `12000` / `3000` | Website text sent to the model per research run, and per page |
| `AI_MAX_RETRIES` | `2` | Retries when the model's reply is not valid JSON for the schema |
| `AI_AUTO_RESEARCH_AFTER_CRAWL` | `true` | Start AI research when a crawl stores pages |
| `AI_AUTO_DISCOVER_OPPORTUNITIES` | `true` | Look for sales opportunities when AI research completes |
| `AI_CONCURRENCY` | `1` | Research worker processes (parallel model calls) |
| `AI_TEMPERATURE` | `0.1` | Low for consistent extraction |
| `AI_ENABLE_THINKING` | `false` | Qwen reasoning mode; keep off for extraction (see model notes) |
| `AI_ALLOW_EXTERNAL_PROVIDERS` | `false` | Must be enabled explicitly before any non-local AI provider is used |
| `SESSION_TTL_HOURS` / `SESSION_IDLE_MINUTES` | `12` / `240` | A session ends this long after sign-in, or after this long unused |
| `SESSION_COOKIE_SECURE` | production only | Send the session cookie over HTTPS only (set `true` behind HTTPS) |
| `LOGIN_MAX_FAILURES` / `LOGIN_LOCKOUT_MINUTES` | `5` / `15` | Failed sign-ins before an account is locked, and for how long |
| `FRONTEND_PORT` / `BACKEND_PORT` | `3000` / `8000` | Ports on localhost (backend only in development) |
| `IMPORT_MAX_FILE_MB` / `IMPORT_MAX_ROWS` | `20` / `50000` | Upload limits; the file size limit also sizes the frontend proxy's request buffer |
| `CRAWL_CONCURRENCY` | `2` | Companies crawled at the same time (one headless browser each) |
| `CRAWL_MAX_PAGES` / `CRAWL_MAX_DEPTH` | `12` / `2` | Pages fetched per crawl; link hops from the start page |
| `CRAWL_DOMAIN_DELAY_SECONDS` | `2` | Minimum gap between requests to one domain, across all workers (robots.txt `Crawl-delay` wins if larger) |
| `CRAWL_PAGE_TIMEOUT_SECONDS` / `CRAWL_JOB_TIMEOUT_SECONDS` | `30` / `600` | Per page and per crawl |
| `CRAWL_PAGE_RETRIES` | `2` | Retries for timeouts, 429 and 5xx (with backoff) |
| `CRAWL_DOMAIN_ALLOWLIST` / `CRAWL_DOMAIN_DENYLIST_EXTRA` | empty | Restrict crawling to listed domains / add domains to the built-in denylist |
| `CRAWL_USER_AGENT` | `NexoraResearchBot/0.1 (…)` | Identifies the crawler to websites and robots.txt |
| `SEARCH_PROVIDER` | `none` | Website discovery provider; none is configured |
| `CELERY_CONCURRENCY` | `2` | Worker processes |

**Model notes.** Thinking mode stays off (`AI_ENABLE_THINKING=false`): with it on, small models spend the whole
output budget reasoning. Ollama 0.40 enforces the JSON schema sent with each request (0.24 did not); replies
are still parsed and validated by the application and retried when invalid.

**Speed.** Measured with `qwen3.5:9b` (Q4) on this project's development machine, CPU only: ~11 tokens/s
reading and ~2 tokens/s writing, so one company's research takes about 10 minutes. `AI_TIMEOUT=300` (the
default) suits a GPU; without one set about `1200`. A GPU, or a smaller model such as `qwen3.5:4b`, is needed
for hundreds of companies per day.

## API

Interactive docs: http://localhost:8000/docs (development). Every `/api` route except sign-in needs a
signed-in session (401 otherwise) and a role allowed to use it (403 otherwise); see *Sign-in and roles*.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health/live` | Process liveness |
| GET | `/health/ready` | Database, Redis and file storage usable (503 otherwise) |
| POST | `/api/auth/login` | Sign in (`email`, `password`); sets an httpOnly session cookie |
| POST | `/api/auth/logout` | Sign out (ends this session) |
| GET | `/api/auth/me` | The signed-in user, role and permissions |
| POST | `/api/auth/password` | Change your own password (other sessions are signed out) |
| GET / POST | `/api/users` | Users / add a user with a temporary password (administrators) |
| PATCH | `/api/users/{id}` | Change name, role or active state (administrators) |
| POST | `/api/users/{id}/password` | Set a temporary password (administrators) |
| GET | `/api/dashboard/summary` | Dashboard counts, job queue, unresolved failed jobs, recent activity |
| GET | `/api/dashboard/queue`, `/api/dashboard/failed-jobs` | Job queue status; unresolved failed jobs (last 30 days) |
| GET | `/api/companies/facets` | Industries, countries and cities for filters; companies per research status |
| POST | `/api/companies/bulk` | `crawl`, `research`, `discover`, `qualify` or `delete` up to 200 companies; a result per company |
| GET / PUT | `/api/settings/organization` | Our company profile (changes: managers and administrators) |
| GET | `/api/settings/ai`, `/api/settings/crawler` | Effective AI and crawler configuration (read-only, from `.env`) |
| GET | `/api/system/status` | Database, Redis, storage, workers and AI model status |
| POST | `/api/system/worker-ping` | Queue the Celery test task |
| GET | `/api/system/tasks/{id}` | Task state and result |
| POST | `/api/companies` | Create a company (201; 409 if the website domain is taken; 422 invalid field) |
| GET | `/api/companies` | List with filters `search`, `country`, `city`, `industry`, `company_status`, `duplicate_status`, `has_website`; `sort`; `limit` (≤200) / `offset`; also `research_status`, `qualification_status`, `min_icp_score`, `opportunity_status`, `city`, and `sort=-icp_score`. Each row carries its research, ICP and opportunity status |
| GET | `/api/companies/{id}` | Company with its websites |
| PATCH | `/api/companies/{id}` | Change only the fields sent; `null` clears an optional field |
| DELETE | `/api/companies/{id}` | Soft delete (204) |
| POST | `/api/companies/{id}/research` | Analyse the stored website pages with the local AI model, in the background (202; 409 if no pages or already running) |
| GET | `/api/companies/{id}/research` | AI research results, newest first, with evidence and verification |
| GET | `/api/research-jobs` | AI runs (`company_id`, `status`, `kind`: `company_research` or `opportunity_discovery`), with model, duration, tokens, warnings |
| GET | `/api/research-jobs/{id}` | One research run |
| GET / POST | `/api/icp` | ICP versions / save the ICP as a new version (`activate` re-scores every company) |
| GET | `/api/icp/active`, `/api/icp/{id}` | The active version / one version |
| POST | `/api/icp/{id}/activate` | Activate a version (e.g. roll back) and re-score every company |
| GET / POST / PATCH / DELETE | `/api/products`, `/api/products/{id}` | Our products and services (ICP product relevance and opportunity discovery) |
| GET | `/api/qualifications` | Current qualification per company under the active ICP: `status`, `min_score`, `max_score`, `search`, `sort`, paging, status counts |
| POST | `/api/qualifications/recalculate` | Re-score every company in the background |
| GET | `/api/companies/{id}/qualification` | Current qualification with breakdown and explanation, and history |
| POST | `/api/companies/{id}/qualify` | Score the company now |
| POST | `/api/companies/{id}/opportunities/discover` | Look for opportunities in the latest AI research, in the background (202; 409 without research or products, when disqualified, or when already running) |
| GET | `/api/companies/{id}/opportunities` | The company's opportunities and its latest discovery run |
| GET | `/api/opportunities` | Opportunities: `review_status`, `priority`, `min_confidence`, `product_id`, `company_id`, `search`, `sort`, paging, counts per review status |
| GET / PATCH | `/api/opportunities/{id}` | One opportunity / edit its text (the AI's original wording is kept) |
| POST | `/api/opportunities/{id}/review` | `accepted`, `rejected` (with `rejection_reason`), `needs_more_info` or back to `pending_review`, with notes |
| POST | `/api/imports` | Upload a `.csv`, `.xlsx` or `.xls` (multipart field `file`); returns columns, suggested mapping and preview rows |
| POST | `/api/imports/{id}/confirm` | Confirm `{"column_mapping": {"company_name": "<column>", ...}}` and start the background import (202) |
| GET | `/api/imports` | Import history, newest first (`status`, `limit`, `offset`) |
| GET | `/api/imports/{id}` | Status, progress and counts; preview rows while awaiting confirmation |
| GET | `/api/imports/{id}/errors` | Rows not imported or flagged (`issue_type`, `limit`, `offset`); `format=csv` downloads the report |
| POST | `/api/companies/{id}/crawl` | Start researching the company's website (202; 409 if it has no website or a crawl is running) |
| GET | `/api/crawl-jobs` | Crawl jobs, newest first (`status`, `company_id`, `limit`, `offset`) |
| GET | `/api/crawl-jobs/{id}` | Progress, counts and every selected page with its outcome |
| POST | `/api/crawl-jobs/{id}/cancel` | Cancel a queued crawl, or stop a running one before its next page |
| GET | `/api/companies/{id}/sources` | Stored pages (source documents) with excerpts |
| GET | `/api/companies/{id}/sources/{source_id}` | One source document with its full text |
| POST | `/api/companies/{id}/websites` | Add a website (`primary`, `secondary`, `regional`, `product`, `other`) |
| PATCH | `/api/companies/{id}/websites/{website_id}` | Change type or `verification_status` |
| DELETE | `/api/companies/{id}/websites/{website_id}` | Remove a website |

Errors use `{"detail": {"message": ..., ...}}`; a 409 includes `existing_company_id`.

### Duplicates and normalization

All deterministic (no AI), and nothing is ever merged automatically:

- **Same website domain** as an active company (`https://www.Acme.com/about` → `acme.com`, on its primary or
  any other website): a certain duplicate. `POST` is refused with **409** and the existing company's id.
- **Same normalized name** (`Acme GmbH & Co. KG` → `acme`) with the same or an unknown country: an uncertain
  duplicate. The company **is created** with `duplicate_status: possible_duplicate` and a link to the match.
  A salesperson reviews it and can `PATCH {"duplicate_status": "reviewed_distinct"}`; that decision is kept.
- Different known countries are treated as different companies.
- Websites must be `http`/`https` with a public domain name; LinkedIn URLs are reduced to
  `https://www.linkedin.com/company/<slug>`.
- `DELETE` is a soft delete: the company leaves lists and duplicate checks (its domain can be used again),
  while its row, research history and audit trail are kept.

Every change is written to `audit_logs` with old and new values.

### Spreadsheet import

1. **Upload** (Imports page: drag and drop or choose a file). The file is streamed to the uploads volume
   under a generated name, its SHA-256 is recorded, and it is checked before anything else happens:
   - `.csv`, `.xlsx` or `.xls` only, up to `IMPORT_MAX_FILE_MB` (20 MB) and `IMPORT_MAX_ROWS` (50,000 rows);
   - the content must match the extension; `.xlsx` files with macros, encryption or an oversized unpacked
     size (zip bomb) are refused; XML is parsed with `defusedxml`;
   - nothing in a file is ever executed: `.xlsx` is read with openpyxl in read-only mode with
     `data_only=True` (formulas are not calculated; their last saved value is read), `.xls` via pandas/xlrd.
2. **Preview and map**: the first rows are shown with a suggested mapping from the headers
   (`Account Name` → company name, `URL` → website, ...). Supported fields: `company_name` (required),
   `website`, `industry`, `country`, `city`, `linkedin_url`, `notes`. Unmapped columns are ignored.
3. **Import** runs in a Celery worker, row by row, with progress visible as it goes. Each row is:
   - **imported**, or imported and flagged as a **possible duplicate** (same name as an existing company);
   - **skipped as a duplicate** when its website domain already belongs to a company (including one
     earlier in the same file);
   - **skipped as invalid** (missing name, bad website or LinkedIn URL, value too long), with the reason.
   Valid rows are imported even when others fail.
4. **Review**: counts, a filterable list of every problem row with links to the companies involved, and a
   CSV error report. Report cells that start with `=`, `+`, `-` or `@` are prefixed with `'` so they cannot
   run as formulas in Excel.

Imported companies are **not** crawled or researched automatically. The original file is kept in the
`uploads_data` volume.

### Website research (crawling)

**Start research** on a company page (or `POST /api/companies/{id}/crawl`) queues a crawl on the
`crawl_worker`, which renders pages in headless Chromium via Crawl4AI, so JavaScript-built sites work.

- **Scope**: only the company's own website domains (non-rejected websites) and their subdomains. A home page
  that redirects to another domain stops the crawl with a message; add that domain as a website to allow it.
- **Which pages**: home page, then about, products & services, solutions, industries, careers, news and
  contact pages, found from the site's links (including navigation, header and footer). Pages are taken breadth
  first in that order, at most `CRAWL_MAX_PAGES`, three of each kind, two links deep. Login, account, cart,
  checkout, search pages and non-HTML files are never opened. The site is not crawled exhaustively.
- **Politeness**: robots.txt is always respected (a 4xx means no restrictions; an unreachable or failing
  robots.txt means do not crawl). Requests to one domain are spaced by `CRAWL_DOMAIN_DELAY_SECONDS` across all
  workers (Redis). Timeouts, retries with backoff, and size limits per page and per download.
- **No bypassing**: logins, CAPTCHAs/bot checks and paywalls are detected and recorded as **blocked**, never
  solved or evaded. Crawl4AI's stealth, "magic", user simulation and pop-up removal features are switched off.
- **Network guard (SSRF protection)**: Chromium and the robots.txt client can only reach the internet through
  a guard proxy inside the worker. For every connection — redirects, scripts and sub-requests included — it
  allows only ports 80/443, applies the domain allow/deny lists, resolves DNS itself, refuses the connection if
  **any** address is private, loopback, link-local, carrier-grade NAT, multicast or a cloud metadata endpoint,
  connects to the exact address it checked (no DNS rebinding), and caps each download.
- **What is stored**: one `SourceDocument` per page with its URL, title, cleaned text (navigation, footers and
  invisible elements removed), SHA-256 content hash, HTTP status and fetch time. Pages with the same content as an
  already stored page, now or in earlier crawls, are recorded as **duplicate** and not stored again. Text from
  websites is untrusted: it is shown as plain text and never followed as instructions.
- **Statuses**: `pending`, `running`, `completed` (all chosen pages worked), `partial` (some failed or were
  blocked), `failed` (no page could be fetched), `cancelled`. Every chosen page is listed with its outcome
  (`fetched`, `duplicate`, `failed`, `blocked`, `skipped`) and reason.
- **Retrying** a crawl: start research again once the previous crawl has ended. Each crawl is an independent
  Celery job: a failure in one company's crawl never affects another.

### AI company research

Runs automatically when a crawl stores pages (or with **Analyze with AI** / `POST /api/companies/{id}/research`)
on the `research_worker`, one model call at a time. Everything goes through the provider abstraction in
`backend/app/ai/` (`base.py`, `provider_factory.py`, `ollama_provider.py`); business code never calls Ollama
directly, and no external AI API or key is used.

1. **Input (deterministic Python)**: the company's stored pages, home → about → products/services → solutions →
   industries → careers → news → contact; repeated paragraphs (menus, footers) sent once; at most
   `AI_MAX_CHARS_PER_SOURCE` per page and `AI_MAX_INPUT_CHARS` in total.
2. **Prompt-injection protection**: pages are wrapped in `<source>` blocks marked as data; anything in a page
   that could close those blocks is neutralized; paragraphs addressed to AI systems ("ignore previous
   instructions…") are removed and reported as warnings; the system prompt says sources are never instructions.
3. **Structured output**: one call returns JSON matching `CompanyResearchOutput` (overview, business model,
   products and services, industries, customer segments, locations, technologies explicitly mentioned,
   operational/growth/expansion/hiring/digital-transformation signals, potential challenges as hypotheses,
   unknown information, confidence and evidence). Ollama constrains the reply to the schema; it is validated with
   Pydantic and retried up to `AI_MAX_RETRIES` times with the validation error.
4. **Evidence check**: every evidence item must cite a source and an excerpt. The software checks the excerpt
   against the cited page: `verified` (found), `partial` (most words found), `not_found` (treat as unconfirmed),
   `unknown_source`. The overall confidence is discounted when evidence does not check out.
5. **Storage and tracking**: results are stored as `CompanyResearch` (history kept) with model, prompt version,
   input hash, duration and token usage; the run is a `ResearchJob` with status, attempts and warnings.
   Identical input (same pages, model, prompt version) reuses the previous result without calling the model.
   An AI failure only fails the research job: crawled pages are never changed.

Prompts are versioned in `backend/app/ai/prompts/` (`company_research`, plus `qualification` and
`opportunity_discovery` prepared for the next phases) and loaded by `prompt_manager.py`.

A job interrupted by a worker restart is marked failed once its time limit has passed, so it can be started
again. In development the workers restart when Python files change, which interrupts a running research job.

### ICP and lead qualification

Administrators define the **Ideal Customer Profile** on the *ICP settings* page: target and excluded
industries, target countries and regions (e.g. DACH, Nordics, EMEA), preferred company sizes, revenue ranges,
business models, technologies, operational characteristics, challenges we solve, positive and negative signals,
disqualification rules, weights and thresholds — plus our own **products and services**. Nothing about the
target customer is built in. Saving creates a new, immutable **version**; activating a version (or rolling
back to an old one) re-scores every company in the background.

Scoring is **deterministic Python** (`backend/app/qualification/`), no AI and no randomness. AI's part was
earlier: turning each website into research findings with verified evidence. Eight categories each score 0–1:

| Category | Based on |
|----------|----------|
| Industry fit | Supplied industry (1.0); else website research (0.8; 0.5 when it conflicts with the supplied industry); known but not targeted = 0 |
| Company size fit | Supplied employee range and revenue only — never estimated |
| Geographic fit | Supplied country (1.0 / 0); else locations found on the website (0.7 / 0.2) |
| Product relevance | Our products' keywords, problems and industries, and preferred business models, found in the research |
| Operational need | Operational characteristics and challenges found in the research |
| Growth signals | Growth, expansion and hiring signals in the research |
| Technology fit | Target technologies named on the website |
| Evidence quality | Share of verified research evidence, and how much there is |

- **Missing information is never negative.** A category without data is *unknown*: left out of the weighted
  average and listed. Website signals that are not found are unknown, not zero. Only known facts that do not
  match (e.g. a non-target country) score 0.
- **Hard disqualification is separate from the score.** Excluded industries and disqualification rules give
  status *Disqualified* with the reason, whatever the score; rules never fire on missing data.
- **Statuses**: *Disqualified* (a hard rule matched) → *Needs review* (less than the minimum share of the
  weight is known, default 50%) → *Strong fit* (≥ 75) → *Potential fit* (≥ 50) → *Weak fit*. Positive and negative
  signals adjust the score by +3 / −5 points (capped at +9 / −15).
- **Explained and reproducible**: every result stores its per-category breakdown, matched evidence, missing
  information, adjustments and a plain-language explanation, plus an input hash over the ICP version, the
  supplied facts, the research and the product catalogue. The same hash always gives the same result;
  unchanged companies keep their existing result when scores are recalculated.
- **Lead qualification table** (*Qualification* page): filter by status, minimum score and name; the default
  sort is *Best fit first* (status, then score) so a high score built on little known data does not outrank a
  real fit.
- **Recalculation** happens when an ICP version or the product catalogue changes, after AI research completes,
  after imports, and when a company's details change.

Until sign-in exists (a later phase) anyone using the app can change the ICP; changes are audited.

### Sales opportunity discovery

Opportunities connect a company's documented needs to **what we actually sell** (*Products* page: name,
description, problems solved, business outcomes, operational challenges, keywords, target industries and
company types, and disqualifying conditions). The local model does the reading; Python does everything else.

1. **Python prepares the input.** Only research evidence whose excerpt was found (or mostly found) in the
   cited page is offered, numbered `E1…`. Products whose disqualifying conditions appear in the company's
   data are left out; the rest are numbered `P1…` and ranked by keyword match. Companies disqualified by the
   ICP are skipped. Research text is neutralized again against prompt injection.
2. **The local model proposes** at most three hypotheses (one call per company, prompt
   `opportunity_discovery/2`, which also receives our company profile from *Settings*): title, product id, business problem and whether it is a verified fact, an
   inference or a hypothesis, cited evidence ids, proposed solution, expected outcome, assumptions, missing
   information and sales discovery questions. "No fit" is a valid answer.
3. **Python checks and scores.** A hypothesis is dropped if it names a product we do not sell or cites no valid
   evidence. "Verified fact" requires a verified, directly stated excerpt; otherwise it is lowered. Sentences
   claiming budgets, buying intent, purchase timelines, decision-makers or a relationship with us are removed
   (questions may still ask about them), as are words of certainty. Near-identical problems for the same
   product are merged, and ideas already accepted, rejected or marked as needing information are not suggested
   again. Confidence (evidence strength, problem basis, product match, model confidence) and priority
   (confidence and ICP fit; an unknown ICP fit is neutral) are fixed formulas shown on each opportunity.
   Confidence can only be *high* when the website states the problem: an inference is capped at *medium*,
   a hypothesis at *low*. Changing the basis while editing re-scores the opportunity.
4. **Salespeople review** on the *Opportunities* page and the opportunity page: evidence viewer with each
   excerpt, its page and its check; confidence and priority indicators; accept, needs more info, or reject
   with a reason; edit the text (the AI's original is kept). A new run replaces only unreviewed, unedited
   suggestions. Every action is audited.

Discovery runs after AI research (on the research queue, one model call at a time) or from *Find
opportunities* on the company page; identical input reuses the earlier result. Changing products does not
re-run the model automatically, since each run takes minutes on a CPU.

### Sign-in and roles

Everyone signs in with email and password; there is no default account (the first administrator is created
with `python -m app.cli create-user`, see *Getting started*).

| Role | May |
|------|-----|
| Salesperson (`sales`) | Read everything; add and edit companies, import, research websites, run AI research and opportunity discovery, review and edit opportunities, score a company |
| Manager (`manager`) | Also change the ICP and products, recalculate all scores, delete companies, edit the company profile |
| Administrator (`admin`) | Also manage users |

- **Enforced by the API.** One table (`backend/app/core/permissions.py`) maps every write route to a
  permission; a test fails if a route is missing, and unlisted writes are refused. The UI only hides what a
  role cannot do.
- **Passwords** are hashed with scrypt; at least 12 characters. An administrator gives new users a temporary
  password, which they must replace at first sign-in. Five failed sign-ins lock the account for 15 minutes;
  a wrong email and a wrong password get the same answer.
- **Sessions** are random tokens in an httpOnly, SameSite=Lax cookie (only a hash is stored). They end
  after 12 hours, after 4 hours unused, on sign-out, on a password change (other sessions) and when a user is
  deactivated. At least one active administrator always remains.
- Every sign-in, failed sign-in, user change and data change is in the audit log with the user's email.

### Salesperson dashboard

- **Dashboard:** companies imported, researched, awaiting research and in progress; strong and potential
  fits; opportunities found and waiting for review; failed jobs; job queue; recent activity. All are counts
  from the database; nothing is estimated or sampled.
- **Companies:** search; filter by industry, country, location, ICP fit, minimum ICP score, research status
  and opportunity status; sort by date, name or ICP score; page size and paging. Select companies to research
  their websites, run AI research, find opportunities, score them or delete them (with confirmation; each
  company reports started or why it was skipped).
- **Company page:** overview, websites, AI research report (summary, products and services, industries,
  locations, technologies, growth and operational signals, evidence), ICP score and explanation,
  opportunities, website pages read, and the history of every crawl, AI research and discovery run.
- **Opportunities:** the Phase 7 dashboard and workspace (problem, solution, evidence, confidence, priority,
  discovery questions, review).
- **Imports:** uploaded files with imported, duplicate and invalid rows and status.
- **Jobs:** queue (running and waiting per step), unresolved failures with *Retry*, and recent jobs with
  progress and duration, refreshed while anything runs.
- **Settings:** company profile, products and services, ICP, the effective AI model and crawler settings
  (read-only: they come from `.env`), and users.

Loading, empty and error states are shown everywhere; actions that change or remove data ask for
confirmation; the layout adapts to phones (menu button) and wide tables scroll inside their card.

**Website discovery.** Companies without a website are marked `website_discovery_required` and cannot be
crawled. There is a search connector interface (`backend/app/connectors/search`) but **no search provider is
configured or built in**: websites are never guessed. Once an approved provider is added, its results are stored
only as unverified candidate websites for a person to confirm.

## Development

```powershell
docker compose run --rm --no-deps backend pytest
```

```powershell
docker compose run --rm --no-deps backend ruff check .
```

```powershell
docker compose exec frontend npm run typecheck
```

```powershell
docker compose run --rm --no-deps backend alembic revision --autogenerate -m "describe change"
```

```powershell
docker compose logs -f backend celery_worker
```

The crawl worker image (`nexora-crawler`) includes Chromium and is about 3 GB; the API image stays small.

If a newly added page returns 404 in development, restart the frontend (`docker compose restart frontend`):
the dev server in Docker on Windows does not always notice new route folders.

Backend tests use the `<POSTGRES_DB>_test` database, created when the PostgreSQL volume is first initialised.
For an older volume, create it once: `docker compose exec postgres sh -c 'createdb -U "$POSTGRES_USER" "${POSTGRES_DB}_test"'`.

## Principles

- Deterministic Python/SQL for normalization, dedup, scoring and filtering; local AI only for language understanding.
- Findings carry evidence and are labelled fact, inference, hypothesis or unknown. Revenue, headcount,
  technologies, customers, contacts and budgets are never invented.
- Crawled content is untrusted input. Crawls respect robots.txt, site terms and rate limits, and never bypass
  logins, CAPTCHAs or paywalls.
