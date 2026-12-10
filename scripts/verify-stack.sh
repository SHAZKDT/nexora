#!/usr/bin/env bash
# Verifies the running Docker stack against the Phase 1 acceptance checks.
#
#   bash scripts/verify-stack.sh                 # all checks, including a stop/start persistence test
#   bash scripts/verify-stack.sh --skip-restart  # everything except the persistence test
#
# Start the stack first (docker compose up -d --build). Works in Git Bash, WSL, Linux and macOS.
# The persistence test runs `docker compose down` (containers only, volumes are kept) and `up -d`,
# and removes the marker data it wrote afterwards.
set -uo pipefail
export MSYS_NO_PATHCONV=1  # stop Git Bash rewriting /app/... paths
cd "$(dirname "$0")/.."

SKIP_RESTART=false
[[ "${1:-}" == "--skip-restart" ]] && SKIP_RESTART=true

env_value() { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- | tr -d '\r'; }
FRONTEND_PORT="$(env_value FRONTEND_PORT)"; FRONTEND_PORT="${FRONTEND_PORT:-3000}"
USE_DOCKER_OLLAMA="$(env_value USE_DOCKER_OLLAMA)"; USE_DOCKER_OLLAMA="${USE_DOCKER_OLLAMA:-y}"
FRONTEND="http://localhost:${FRONTEND_PORT}"

FAILED=0
pass() { printf '  \033[32mPASS\033[0m %s\n' "$1"; }
fail() { printf '  \033[31mFAIL\033[0m %s\n' "$1"; FAILED=$((FAILED + 1)); }
warn() { printf '  \033[33mWARN\033[0m %s\n' "$1"; }
section() { printf '\n%s\n' "$1"; }

# GET/POST a backend URL from inside the backend container; prints the response body.
backend() {
  docker compose exec -T backend python - "$@" <<'PY'
import sys, urllib.request, urllib.error
method, path = sys.argv[1], sys.argv[2]
req = urllib.request.Request("http://localhost:8000" + path, method=method, data=b"" if method == "POST" else None)
try:
    print(urllib.request.urlopen(req, timeout=30).read().decode())
except urllib.error.HTTPError as e:
    print(e.read().decode()); sys.exit(1)
PY
}
# Read a dotted key from JSON on stdin, e.g. json_get components.ai.status
json_get() {
  docker compose exec -T backend python -c 'import sys,json
v=json.load(sys.stdin)
for k in sys.argv[1].split("."): v=v.get(k) if isinstance(v,dict) else None
print("" if v is None else v)' "$1"
}
psql_q() { docker compose exec -T postgres sh -c "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -tAc \"$1\""; }

wait_healthy() {
  local deadline=$((SECONDS + 240))
  while (( SECONDS < deadline )); do
    local not_ready
    not_ready="$(docker compose ps --format '{{.Service}} {{.Status}}' | grep -v 'ollama-init' | grep -vc '(healthy)')"
    [[ "$not_ready" == "0" ]] && return 0
    sleep 5
  done
  return 1
}

section "1. Containers"
expected="backend celery_worker crawl_worker research_worker frontend postgres redis"
[[ "$USE_DOCKER_OLLAMA" == "y" ]] && expected="$expected ollama"
for svc in $expected; do
  st="$(docker compose ps --format '{{.Service}}|{{.Status}}' | grep "^${svc}|" | cut -d'|' -f2)"
  if [[ "$st" == *"(healthy)"* ]]; then pass "$svc: $st"; else fail "$svc: ${st:-not running}"; fi
done
[[ "$USE_DOCKER_OLLAMA" != "y" ]] && pass "ollama container not expected (USE_DOCKER_OLLAMA=$USE_DOCKER_OLLAMA, using host Ollama)"

section "2. Frontend"
for path in / /login /dashboard /companies; do
  code="$(curl -sL -o /dev/null -w '%{http_code}' "$FRONTEND$path")"
  [[ "$code" == "200" ]] && pass "GET $FRONTEND$path -> 200" || fail "GET $FRONTEND$path -> $code"
done
# The API needs a signed-in user: an anonymous request through the proxy must reach the backend and get 401.
code="$(curl -s -o /dev/null -w '%{http_code}' "$FRONTEND/api/system/status")"
[[ "$code" == "401" ]] && pass "frontend proxies /api to backend, which requires sign-in (401)" || fail "frontend /api proxy -> $code (expected 401)"

section "3. Backend health"
backend GET /health/live >/dev/null && pass "/health/live" || fail "/health/live"
ready="$(backend GET /health/ready)" && pass "/health/ready: $ready" || fail "/health/ready: $ready"
# Component status and the worker test run inside the backend container (operator checks, like the
# CLI), so they need no user account.
status="$(docker compose exec -T backend python -c "from app.api.routes.system import system_status; print(system_status().model_dump_json())")"

section "4. PostgreSQL"
[[ "$(echo "$status" | json_get components.database.status)" == "ok" ]] && pass "backend connects to PostgreSQL" || fail "backend -> PostgreSQL"
rev="$(psql_q 'SELECT version_num FROM alembic_version')"
[[ -n "$rev" ]] && pass "Alembic migrations applied (revision $rev)" || fail "no Alembic revision found"

section "5. Redis"
[[ "$(echo "$status" | json_get components.redis.status)" == "ok" ]] && pass "backend connects to Redis" || fail "backend -> Redis"

section "6. Celery"
task_id="$(docker compose exec -T backend python -c "from app.workers.tasks.system import ping; print(ping.delay().id)" | tr -d '\r')"
state=""
for _ in $(seq 1 20); do
  state="$(docker compose exec -T backend python -c "import sys; from celery.result import AsyncResult; from app.workers.celery_app import celery_app; print(AsyncResult(sys.argv[1], app=celery_app).state)" "$task_id" | tr -d '\r')"
  [[ "$state" == "SUCCESS" || "$state" == "FAILURE" ]] && break
  sleep 1
done
[[ "$state" == "SUCCESS" ]] && pass "worker executed test task $task_id" || fail "test task state: ${state:-unknown}"

section "7. Ollama"
ai_status="$(echo "$status" | json_get components.ai.status)"
ai_detail="$(echo "$status" | json_get components.ai.detail)"
case "$ai_status" in
  ok) pass "backend connects to Ollama: $ai_detail" ;;
  degraded) warn "backend reaches Ollama but: $ai_detail" ;;
  *) fail "Ollama: $ai_detail" ;;
esac

section "8. File storage"
[[ "$(echo "$status" | json_get components.storage.status)" == "ok" ]] && pass "uploads and research volumes writable" || fail "storage: $(echo "$status" | json_get components.storage.detail)"

section "9. Persistence across restarts"
if $SKIP_RESTART; then
  warn "skipped (--skip-restart)"
else
  marker="verify-$(date +%s)"
  psql_q "CREATE TABLE IF NOT EXISTS _verify_persistence (marker text); INSERT INTO _verify_persistence VALUES ('$marker');" >/dev/null
  docker compose exec -T redis redis-cli SET _verify_persistence "$marker" >/dev/null
  docker compose exec -T backend sh -c "echo $marker > /app/storage/uploads/.verify && echo $marker > /app/storage/research/.verify"

  echo "  stopping and removing containers (volumes kept)..."
  docker compose down >/dev/null 2>&1
  echo "  starting again..."
  docker compose up -d >/dev/null 2>&1
  if wait_healthy; then pass "stack healthy again after down/up"; else fail "stack not healthy within 4 minutes"; fi

  [[ "$(psql_q "SELECT marker FROM _verify_persistence WHERE marker='$marker'")" == "$marker" ]] \
    && pass "PostgreSQL row survived" || fail "PostgreSQL row lost"
  [[ "$(docker compose exec -T redis redis-cli GET _verify_persistence | tr -d '\r')" == "$marker" ]] \
    && pass "Redis key survived" || fail "Redis key lost"
  for dir in uploads research; do
    [[ "$(docker compose exec -T backend cat "/app/storage/$dir/.verify" 2>/dev/null | tr -d '\r')" == "$marker" ]] \
      && pass "$dir file survived" || fail "$dir file lost"
  done
  if [[ "$USE_DOCKER_OLLAMA" == "y" ]]; then
    models="$(docker compose exec -T ollama ollama list | tail -n +2 | awk '{print $1}' | tr '\n' ' ')"
    [[ -n "$models" ]] && pass "Ollama models still present: $models" || warn "no Ollama models in the volume"
  fi

  psql_q "DROP TABLE _verify_persistence" >/dev/null
  docker compose exec -T redis redis-cli DEL _verify_persistence >/dev/null
  docker compose exec -T backend rm -f /app/storage/uploads/.verify /app/storage/research/.verify
fi

echo
if (( FAILED == 0 )); then echo "All checks passed."; else echo "$FAILED check(s) failed."; exit 1; fi
