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
| Next | File import, website discovery, crawling, AI research, ICP scoring, opportunities, dashboard, authentication | Planned |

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

## API

Interactive docs: http://localhost:8000/docs (development).

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health/live` | Process liveness |
| GET | `/health/ready` | Database, Redis and file storage usable (503 otherwise) |
| GET | `/api/system/status` | Database, Redis, storage, workers and AI model status |
| POST | `/api/system/worker-ping` | Queue the Celery test task |
| GET | `/api/system/tasks/{id}` | Task state and result |
| POST | `/api/companies` | Create a company (201; 409 if the website domain is taken; 422 invalid field) |
| GET | `/api/companies` | List with filters `search`, `country`, `city`, `industry`, `company_status`, `duplicate_status`, `has_website`; `sort`; `limit` (≤200) / `offset` |
| GET | `/api/companies/{id}` | Company with its websites |
| PATCH | `/api/companies/{id}` | Change only the fields sent; `null` clears an optional field |
| DELETE | `/api/companies/{id}` | Soft delete (204) |
| GET | `/api/companies/{id}/research` | Research results, newest first (empty until research runs) |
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
