# Architecture

```
browser ──► frontend (Next.js) ──/api/*──► backend (FastAPI) ──► postgres
                                              │             └──► redis ◄──── celery_worker
                                              └──────────────────────────► ollama (local LLM)
```

The browser only talks to the Next.js server. Requests under `/api/*` are forwarded server-side to
`BACKEND_INTERNAL_URL` (`http://backend:8000`), so the backend address is never exposed to the browser
(see `frontend/next.config.ts` and `frontend/src/lib/config.ts`).

## Services

| Service | Image | Purpose | Published |
|---------|-------|---------|-----------|
| `frontend` | `frontend/Dockerfile` | Next.js UI (dev server in development, standalone server in production) | `127.0.0.1:${FRONTEND_PORT}` |
| `backend` | `backend/Dockerfile` | FastAPI; applies Alembic migrations on start | development only: `127.0.0.1:${BACKEND_PORT}` |
| `celery_worker` | same image as backend | Background jobs on the default queue (imports, checks) | no |
| `research_worker` | same image as backend | AI research on the `research` queue; `AI_CONCURRENCY` processes (default 1) | no |
| `crawl_worker` | `backend/Dockerfile` target `crawler` (adds Crawl4AI + Chromium) | Website crawls on the `crawl` queue; `CRAWL_CONCURRENCY` processes | no |
| `postgres` | `postgres:16-alpine` | Structured data | no |
| `redis` | `redis:7-alpine` | Celery broker (db 0) and results (db 1); append-only persistence | no |
| `ollama` | `ollama/ollama` | Local model runtime (`USE_DOCKER_OLLAMA=y` only) | no |
| `ollama-init` | `ollama/ollama` | One-shot: downloads `OLLAMA_MODEL` only if missing (`USE_DOCKER_OLLAMA=y` only) | no |

`celery_beat` will be added when scheduled jobs are introduced.

## Networks

| Network | Type | Members |
|---------|------|---------|
| `data` | `internal: true` (no outbound access, unreachable from outside Docker) | postgres, redis, backend, celery_worker, research_worker, crawl_worker |
| `app` | bridge | frontend, backend, celery_worker, research_worker, crawl_worker, ollama |

PostgreSQL, Redis and Ollama publish no ports. With `USE_DOCKER_OLLAMA=n`, backend and worker reach the
host's Ollama through `host.docker.internal` (mapped to the host gateway on Linux).

### Crawler network guard

The crawl worker itself sits on both networks (it must reach PostgreSQL and Redis), so the browser is not
trusted with direct network access. Each crawl starts a guard proxy on `127.0.0.1` in the worker
(`app/crawler/netguard.py`); Chromium is launched with that proxy (including for loopback addresses) and with
QUIC and WebRTC UDP disabled, and robots.txt is fetched through it too. The guard resolves every host itself,
refuses any non-public or metadata address, and connects to the checked IP, so redirects, page scripts and DNS
rebinding cannot reach internal services.

```
Chromium ──► guard proxy (127.0.0.1) ──► DNS check ──► public IP only ──► website
                        └── refuses: private / loopback / link-local / metadata / non-80/443 / denylisted
```

## Volumes

| Volume | Mounted at | Holds |
|--------|-----------|-------|
| `postgres_data` | postgres `/var/lib/postgresql/data` | Database |
| `redis_data` | redis `/data` | Queue state (AOF) |
| `ollama_models` | ollama `/root/.ollama` | Downloaded models |
| `uploads_data` | backend + worker `/app/storage/uploads` | Uploaded spreadsheets (file import) |
| `research_data` | backend + worker `/app/storage/research` | Crawled pages, reports (crawling, research) |

`docker compose down` keeps volumes; only `docker compose down -v` deletes them.

## Backend layout (`backend/app`)

```
api/            HTTP routes: health, routes/system, routes/companies, routes/imports, routes/crawl
crawler/        crawl engine, Crawl4AI fetcher, URL/network policy, guard proxy, robots.txt, rate limiter
connectors/     external connectors (search provider interface for website discovery; none configured)
core/           settings, JSON logging, Redis client, storage paths
db/             SQLAlchemy base and session
models/         15 entities, see data-model.md
schemas/        Pydantic request/response models
repositories/   database access
services/       business logic: company management + duplicate rules, normalization, health checks
ai/             AIProvider interface (base.py), provider_factory.py, ollama_provider.py, output schemas,
                prompt_manager.py + versioned prompts/, research_service.py (input, injection guard, evidence)
workers/        Celery app and tasks (system.ping is the test task)
```

Business code depends only on `app.ai.base.AIProvider`; the runtime is selected by `AI_PROVIDER`. Adding
llama.cpp later means one provider class and one factory branch. Providers that would send data outside the
deployment are refused unless `AI_ALLOW_EXTERNAL_PROVIDERS=true`.
