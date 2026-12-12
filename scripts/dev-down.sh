#!/usr/bin/env bash
# Stop what dev-up.sh started locally: ingest worker, FastAPI, simulator.
# The Docker infra (postgres, timescaledb, redis, rabbitmq) stays up unless --wipe.
# Never touches the compose app stack (api, workers, simulator containers).
#
#   ./scripts/dev-down.sh
#   ./scripts/dev-down.sh --wipe   # also docker compose down -v (deletes ALL volumes)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
source "$SCRIPT_DIR/lib.sh"

WIPE=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      echo "Usage: $0 [--wipe]   (--wipe: docker compose down -v, deletes all volumes)"
      exit 0
      ;;
    --wipe)
      WIPE=1
      shift
      ;;
    *)
      die "Unknown flag: $1"
      ;;
  esac
done

ensure_dirs
log "Stopping simulator, uvicorn, ingest worker"
stop_python_stack

if [[ "$WIPE" -eq 1 ]]; then
  clashing="$(compose_clashing_services)"
  if [[ -n "$clashing" ]]; then
    die "The compose app stack is running ($clashing). Not wiping its volumes from dev-down.sh.
  Run 'docker compose down -v' yourself if you really mean it."
  fi
  warn "Stopping Docker infra and deleting volumes"
  compose down -v
else
  log "Leaving Docker infra running (use --wipe to remove volumes)"
fi

rm -f "$URL_FILE" "$RUN_DIR/access_token"
ok "Python stack stopped"
