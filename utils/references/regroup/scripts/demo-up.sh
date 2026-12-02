#!/usr/bin/env bash
# Start only the Signal Lift local-dev services this week's regroup demo needs.
#
# Usage: demo-up.sh [service ...]       (no args: the SERVICES list below)
#        demo-up.sh --down              (stop the demo stack, keep volumes)
# Env:   SIGNAL_LIFT_REPO   checkout to run from (default: the V1 main checkout)
#        DEMO_BUILD=0       skip the image rebuild when images are already current
set -euo pipefail

# The regroup module rewrites this line with the week's services.
SERVICES=(dashboard)

REPO="${SIGNAL_LIFT_REPO:-$HOME/Documents/Signal-lift-Dev/V1/signal-lift-dev}"
STACK_DIR="$REPO/deploy/dockers/local-dev"
ROOT_ENV="$REPO/.env"
COMPOSE=(docker compose -p signal-lift-local-dev --env-file "$ROOT_ENV")

[ -d "$STACK_DIR" ] || { echo "==> no local-dev stack at $STACK_DIR (set SIGNAL_LIFT_REPO)" >&2; exit 1; }
cd "$STACK_DIR"

if [ "${1:-}" = "--down" ]; then
  "${COMPOSE[@]}" stop
  exit 0
fi
[ "$#" -gt 0 ] && SERVICES=("$@")

[ -f "$ROOT_ENV" ] || { echo "==> $ROOT_ENV missing; run 'uv run invoke setup.env' in the repo" >&2; exit 1; }

# The stack borrows postgres-18 and its appnet network; start them if they are down.
if ! docker exec postgres-18 pg_isready -q 2>/dev/null; then
  echo "==> starting postgres-18…"
  (cd ../postgres-18 && docker compose up -d)
  until docker exec postgres-18 pg_isready -q 2>/dev/null; do printf '.'; sleep 2; done
  echo
fi

echo "==> starting: ${SERVICES[*]} (plus their dependencies)"
if [ "${DEMO_BUILD:-1}" = "1" ]; then
  "${COMPOSE[@]}" build "${SERVICES[@]}"
fi
"${COMPOSE[@]}" up -d "${SERVICES[@]}"

# admin backs every app service; wait for it when it is part of the run.
if "${COMPOSE[@]}" ps --services | grep -qx admin; then
  printf '==> waiting for admin'
  until [ "$("${COMPOSE[@]}" ps admin --format '{{.Health}}' 2>/dev/null || true)" = "healthy" ]; do
    printf '.'; sleep 3
  done
  echo ' ready.'
fi

running=$("${COMPOSE[@]}" ps --services --status running)
echo
echo "==> up. Open:"
grep -qx dashboard <<<"$running" && echo "  Dashboard:     http://localhost:7778/   (Reflex UI at /dashboard)"
grep -qx admin <<<"$running"     && echo "  Django admin:  http://localhost:8002/admin/"
grep -qx dagster <<<"$running"   && echo "  Dagster:       http://localhost:3001/"
grep -qx mailpit <<<"$running"   && echo "  Mail inbox:    http://localhost:8026/"
echo "  Stop after the demo:  $0 --down"
