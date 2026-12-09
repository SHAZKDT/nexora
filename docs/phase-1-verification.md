# Phase 1 verification

Run on 2026-12-09, Windows 11 with Docker Desktop 29.9.3, development stack (`docker compose up --build`),
`USE_DOCKER_OLLAMA=n` with host Ollama 0.24.0 and `qwen3.5:4b`. Re-run any time with
`bash scripts/verify-stack.sh`.

| Requirement | How it was checked | Result |
|-------------|--------------------|--------|
| `docker compose up --build` starts the application | Rebuilt and started; all services reported `(healthy)` | Pass |
| Frontend loads | `GET /`, `/dashboard`, `/companies` → 200; `/api/*` proxied to the backend | Pass |
| Backend health endpoint works | `/health/live` ok; `/health/ready` → database, redis, storage ok | Pass |
| PostgreSQL connection works | System status `database: ok`; Alembic revision `c89b34379ffc` applied | Pass |
| Redis connection works | System status `redis: ok` | Pass |
| Celery worker executes a task | `system.ping` queued via the API, state `SUCCESS` | Pass |
| Backend can connect to Ollama (host mode) | System status `ai: ok`, `qwen3.5:4b on this computer`; a real chat call returned output | Pass |
| Backend can connect to Ollama (Docker mode) | `ollama` service started, backend reached `http://ollama:11434` (Ollama 0.40.21); no model downloaded | Pass |
| Model downloaded only when missing | `init-model.sh` with a present model: "already present; nothing to download"; with a missing one: download attempted | Pass |
| Data persists across container restarts | Marker written to PostgreSQL, Redis, uploads and research volumes; `docker compose down` + `up -d`; all four markers read back, then removed | Pass |
| Backend tests | 45 passed against PostgreSQL in Docker; ruff clean | Pass |
| Frontend | `tsc --noEmit` clean; production images build | Pass |

Not covered: the Docker-mode check stopped short of downloading a model into the container, so a
model call through the Docker `ollama` service was not exercised in this run (it was in an earlier run
with `qwen3:8b`).
