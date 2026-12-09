# Nexora — B2B Sales Intelligence & Opportunity Discovery

Nexora automates repetitive sales research: import companies, find and crawl their public websites,
understand what they do, score them against your Ideal Customer Profile, and surface evidence-backed
opportunities to salespeople. All AI runs on **local open-weight models** through Ollama; no paid LLM API
is required.

The platform is built **phase by phase**; each phase is completed and tested before the next starts.

| Phase | Scope | Status |
|------:|-------|--------|
| 1 | **Foundation** — Docker stack, FastAPI, PostgreSQL + Alembic, Redis, Celery, Ollama, storage volumes, Next.js shell | ✅ Done ([verification](docs/phase-1-verification.md)) |
| 2 | File import — Excel/CSV upload, column mapping, validation, dedup, import reports | Planned |
| 3 | Website discovery (approved search provider) and SSRF-safe URL policy (DNS/IP/redirect validation) | Planned |
| 4 | Crawling — Crawl4AI/Playwright, robots.txt, rate limits, page selection, boilerplate removal, content hashing | Planned |
| 5 | Extraction & AI analysis — activities, products, industries, signals; evidence linking; prompt-injection defences; caching | Planned |
| 6 | ICP definition and deterministic weighted scoring | Planned |
| 7 | Opportunity hypotheses and research reports (fact / inference / hypothesis / unknown) | Planned |
| 8 | Salesperson dashboard, review workflow | Planned |
| 9 | Authentication, roles, audit views, production hardening, throughput tuning (100–500 sites/day) | Planned |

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

4. Open the app at http://localhost:3000 (or the `FRONTEND_PORT` you set). In development the API docs are
   at http://localhost:8000/docs.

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
| `OLLAMA_MODEL` | `qwen3:8b` | Model used for analysis |
| `AI_CONTEXT_TOKENS` / `AI_MAX_OUTPUT_TOKENS` | `8192` / `1024` | Context window and output cap per call |
| `AI_TEMPERATURE` | `0.1` | Low for consistent extraction |
| `AI_ENABLE_THINKING` | `false` | Qwen reasoning mode; keep off for extraction (see model notes) |
| `AI_ALLOW_EXTERNAL_PROVIDERS` | `false` | Must be enabled explicitly before any non-local AI provider is used |
| `FRONTEND_PORT` / `BACKEND_PORT` | `3000` / `8000` | Ports on localhost (backend only in development) |
| `CELERY_CONCURRENCY` | `2` | Worker processes |

**Model notes.** Tested with `qwen3.5:4b` on a host Ollama 0.24.0: with thinking on, the whole token budget
went to reasoning and the answer was empty; with thinking off the answer arrives, but the JSON schema in
`format` was not enforced. AI output is therefore parsed and validated by the application, never trusted to
match a schema.

## API (Phase 1)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health/live` | Process liveness |
| GET | `/health/ready` | Database, Redis and file storage usable (503 otherwise) |
| GET | `/api/v1/system/status` | Database, Redis, storage, workers and AI model status |
| POST | `/api/v1/system/worker-ping` | Queue the Celery test task |
| GET | `/api/v1/system/tasks/{id}` | Task state and result |
| GET | `/api/v1/companies?search=&limit=&offset=` | List/search companies |
| POST | `/api/v1/companies` | Create a company (409 duplicate, 422 invalid website) |
| GET | `/api/v1/companies/{id}` | Company with websites |

Duplicate detection is deterministic: same normalized domain (`https://www.Acme.com/about` → `acme.com`),
or without a domain, same normalized name (`Acme GmbH & Co. KG` → `acme`) in the same country. Only
`http`/`https` websites with public domain names are accepted. Every state change is written to `audit_logs`.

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

Backend tests use the `<POSTGRES_DB>_test` database, created when the PostgreSQL volume is first initialised.
For an older volume, create it once: `docker compose exec postgres sh -c 'createdb -U "$POSTGRES_USER" "${POSTGRES_DB}_test"'`.

## Principles

- Deterministic Python/SQL for normalization, dedup, scoring and filtering; local AI only for language understanding.
- Findings carry evidence and are labelled fact, inference, hypothesis or unknown. Revenue, headcount,
  technologies, customers, contacts and budgets are never invented.
- Crawled content is untrusted input. Crawls respect robots.txt, site terms and rate limits, and never bypass
  logins, CAPTCHAs or paywalls.
