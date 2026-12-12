#!/usr/bin/env bash
# Local-venv dev stack: Docker runs only the infra, the app runs from your venvs.
#
#   Docker:  postgres, timescaledb, redis, rabbitmq (+ one-shot migrate)
#   Local:   ingest worker, FastAPI (uvicorn --reload on :8000), simulator (:8765)
#
# It does not start the compose api / workers / simulator. If the full compose
# stack (`docker compose up -d`) is already running, or anything else holds
# port 8000, it refuses instead of starting a second API and simulator.
# Use one or the other: the compose stack (see README Quick start) or this.
#
#   ./scripts/dev-up.sh
#   ./scripts/dev-up.sh --email you@example.com --password secret
#   ./scripts/dev-up.sh --wipe     # docker compose down -v first (deletes ALL volumes)
#   ./scripts/dev-up.sh --open     # open the energy console in a browser
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "$SCRIPT_DIR/lib.sh"

WIPE=0
OPEN_BROWSER=0
load_credentials

usage() {
  cat <<'EOF'
Start the local-venv Volta stack: Docker infra + local API, ingest worker, simulator.

  ./scripts/dev-up.sh
  ./scripts/dev-up.sh --email you@example.com --password secret
  ./scripts/dev-up.sh --wipe     # docker compose down -v first (deletes ALL volumes)
  ./scripts/dev-up.sh --open

Order: Docker infra (postgres, timescaledb, redis, rabbitmq; healthy) → migrate
→ ingest worker → uvicorn /ready → simulator → login.

Refuses to start when the compose api / simulator / ingest-worker containers
are running or port 8000 is busy. Stop the compose app first with:
  docker compose stop api simulator ingest-worker

Credentials (first match wins):
  1. --email / --password
  2. VOLTA_DEV_EMAIL / VOLTA_DEV_PASSWORD
  3. scripts/dev-credentials.env

Stop later with: ./scripts/dev-down.sh
Status:          ./scripts/dev-status.sh
Fresh JWT URL:   ./scripts/dev-url.sh
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --wipe)
      WIPE=1
      shift
      ;;
    --open)
      OPEN_BROWSER=1
      shift
      ;;
    --email)
      VOLTA_DEV_EMAIL="${2:?--email needs a value}"
      shift 2
      ;;
    --password)
      VOLTA_DEV_PASSWORD="${2:?--password needs a value}"
      shift 2
      ;;
    *)
      die "Unknown flag: $1 (try --help)"
      ;;
  esac
done

ensure_dirs
require_venvs
command -v docker >/dev/null || die "docker is not on PATH"
command -v curl >/dev/null || die "curl is not on PATH"

clashing="$(compose_clashing_services)"
if [[ -n "$clashing" ]]; then
  die "The compose stack is running ($clashing). dev-up.sh would start a second API on :$API_PORT and a second simulator.
  Use the compose stack as it is, or stop those services first:
    docker compose stop ${clashing}"
fi

if [[ "$WIPE" -eq 1 ]]; then
  warn "Wiping Docker volumes (all compose containers and volumes)"
  stop_python_stack
  compose down -v
fi

log "Stopping leftover local Python processes (Docker stays up)"
stop_python_stack

if port_in_use "$API_PORT"; then
  die "Port $API_PORT is already in use by another process. Free it, then run dev-up.sh again."
fi

log "Starting Docker infra: ${INFRA_SERVICES[*]}"
compose up -d --wait --wait-timeout 180 "${INFRA_SERVICES[@]}" \
  || { compose ps >&2 || true; die "Docker infra did not become healthy. Is the Docker daemon running?"; }
ok "Docker infra healthy (Postgres :5434, Timescale :5433, Redis :6379, RabbitMQ :5672)"

log "Running database migrations (compose migrate, one-shot)"
compose run --rm --no-deps -T migrate || die "Migrations failed (docker compose run --rm migrate)"
ok "Migrations applied"

log "Starting ingest worker"
start_detached "$INGEST_PID_FILE" "$INGEST_LOG" "$BACKEND_DIR" \
  "$BACKEND_PY" -m app.workers.ingest
wait_for_log "$INGEST_LOG" "ingest worker consuming" 90 "ingest worker consuming queue" \
  || die "Ingest worker failed. See $INGEST_LOG"

log "Starting FastAPI (uvicorn --reload)"
start_detached "$UVICORN_PID_FILE" "$UVICORN_LOG" "$BACKEND_DIR" \
  "$BACKEND_DIR/venv/bin/uvicorn" main:app --reload --host "$API_HOST" --port "$API_PORT"
wait_http_ok "http://${API_HOST}:${API_PORT}/health" 60 "GET /health" \
  || { tail -n 40 "$UVICORN_LOG" >&2; die "uvicorn failed. See $UVICORN_LOG"; }
wait_ready 90 || { tail -n 40 "$UVICORN_LOG" >&2; die "API not ready"; }
wait_onboarding_profiles 90 || { tail -n 40 "$UVICORN_LOG" >&2; die "onboarding profiles not reachable"; }

log "Starting simulator (live weather + dashboard + RabbitMQ)"
start_detached "$SIM_PID_FILE" "$SIM_LOG" "$ROOT" \
  "$SIM_PY" -m simulator.main \
    --rabbitmq-url "$RABBITMQ_URL" \
    --weather-mode live \
    --dashboard \
    --quiet
wait_for_log "$SIM_LOG" "Dashboard listening" 90 "simulator dashboard :$DASH_PORT" \
  || die "Simulator failed. See $SIM_LOG"

if grep -q "onboarding profiles unavailable" "$SIM_LOG"; then
  warn "Simulator started before profiles loaded; it will retry. Check $SIM_LOG"
else
  ok "Simulator reached the API for onboarding profiles"
fi

login_and_write_url || true

if [[ "$OPEN_BROWSER" -eq 1 && -f "$URL_FILE" ]]; then
  url="$(tr -d '[:space:]' < "$URL_FILE")"
  if command -v wslview >/dev/null 2>&1; then
    wslview "$url" >/dev/null 2>&1 || true
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$url" >/dev/null 2>&1 || true
  fi
fi

ok "Stack is up. Logs: $LOG_DIR"
ok "Stop with: $SCRIPT_DIR/dev-down.sh"
