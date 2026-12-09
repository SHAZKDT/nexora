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
| `celery_worker` | same image as backend | Background jobs | no |
| `postgres` | `postgres:16-alpine` | Structured data | no |
| `redis` | `redis:7-alpine` | Celery broker (db 0) and results (db 1); append-only persistence | no |
| `ollama` | `ollama/ollama` | Local model runtime (`USE_DOCKER_OLLAMA=y` only) | no |
| `ollama-init` | `ollama/ollama` | One-shot: downloads `OLLAMA_MODEL` only if missing (`USE_DOCKER_OLLAMA=y` only) | no |

`celery_beat` will be added when scheduled jobs are introduced.

## Networks

| Network | Type | Members |
|---------|------|---------|
| `data` | `internal: true` (no outbound access, unreachable from outside Docker) | postgres, redis, backend, celery_worker |
| `app` | bridge | frontend, backend, celery_worker, ollama |

PostgreSQL, Redis and Ollama publish no ports. With `USE_DOCKER_OLLAMA=n`, backend and worker reach the
host's Ollama through `host.docker.internal` (mapped to the host gateway on Linux).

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
api/            HTTP routes: health, routes/system, routes/companies
core/           settings, JSON logging, Redis client, storage paths
db/             SQLAlchemy base and session
models/         15 entities, see data-model.md
schemas/        Pydantic request/response models
repositories/   database access
services/       business logic: company management + duplicate rules, normalization, health checks
ai/             provider-neutral AIProvider interface, Ollama implementation, factory
workers/        Celery app and tasks (system.ping is the test task)
```

Business code depends only on `app.ai.base.AIProvider`; the runtime is selected by `AI_PROVIDER`. Adding
llama.cpp later means one provider class and one factory branch. Providers that would send data outside the
deployment are refused unless `AI_ALLOW_EXTERNAL_PROVIDERS=true`.
