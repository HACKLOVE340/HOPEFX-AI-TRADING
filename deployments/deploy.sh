#!/usr/bin/env bash
# HOPEFX-AI-TRADING — VPS deploy script (runs ON the server)
# =============================================================================
# Called by .github/workflows/deploy.yml over SSH after `git reset --hard
# origin/main`, or run manually:  bash deployments/deploy.sh
#
# It loads an optional immutable CI app image, rebuilds only the other locally
# built services, and (re)starts the Docker stack, then health-checks the API.
# Without the CI image variables it retains the manual local rebuild behavior.
#
# Env overrides (optional):
#   COMPOSE_FILE   compose file to use            (default: docker-compose.yml)
#   HEALTH_URL     health endpoint to poll        (default: http://localhost:8000/api/health/live)
#   HEALTH_RETRIES how many 3s polls before fail  (default: 40  → ~2 min)
#   COMPOSE_ARGS   extra args, e.g. a subset of services or a --profile
#   DEPLOY_IMAGE_ARCHIVE      CI-produced docker save archive (optional)
#   DEPLOY_IMAGE_REF          tag contained in that archive (required with archive)
#   DEPLOY_EXPECTED_IMAGE_ID  exact OCI image config ID (required with archive)
#   DEPLOY_IMAGE_ARCHIVE_SHA256 expected archive hash (required with archive)
# =============================================================================
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml}"
HEALTH_URL="${HEALTH_URL:-http://localhost:8000/api/health/live}"
HEALTH_RETRIES="${HEALTH_RETRIES:-40}"
COMPOSE_ARGS="${COMPOSE_ARGS:-}"
DEPLOY_IMAGE_ARCHIVE="${DEPLOY_IMAGE_ARCHIVE:-}"
DEPLOY_IMAGE_REF="${DEPLOY_IMAGE_REF:-}"
DEPLOY_EXPECTED_IMAGE_ID="${DEPLOY_EXPECTED_IMAGE_ID:-}"
DEPLOY_IMAGE_ARCHIVE_SHA256="${DEPLOY_IMAGE_ARCHIVE_SHA256:-}"

log() { echo "[deploy $(date -u +%H:%M:%S)] $*"; }

if [ -n "$DEPLOY_IMAGE_ARCHIVE" ] || [ -n "$DEPLOY_IMAGE_REF" ] || [ -n "$DEPLOY_EXPECTED_IMAGE_ID" ]; then
  if [ -z "$DEPLOY_IMAGE_ARCHIVE" ] || [ -z "$DEPLOY_IMAGE_REF" ] || [ -z "$DEPLOY_EXPECTED_IMAGE_ID" ] || [ -z "$DEPLOY_IMAGE_ARCHIVE_SHA256" ]; then
    log "ERROR: immutable image deployment requires archive, ref, image ID, and archive SHA-256."
    exit 1
  fi
  if [[ ! "$DEPLOY_IMAGE_REF" =~ ^[A-Za-z0-9._/-]+:ci-[0-9a-f]{40}$ ]]; then
    log "ERROR: immutable image ref is not a commit-bound CI tag."
    exit 1
  fi
  if [[ ! "$DEPLOY_EXPECTED_IMAGE_ID" =~ ^sha256:[0-9a-f]{64}$ ]] || [[ ! "$DEPLOY_IMAGE_ARCHIVE_SHA256" =~ ^[0-9a-f]{64}$ ]]; then
    log "ERROR: immutable image identity is not canonical."
    exit 1
  fi
  if [ ! -f "$DEPLOY_IMAGE_ARCHIVE" ]; then
    log "ERROR: immutable image archive is missing."
    exit 1
  fi
  actual_archive_sha256="$(sha256sum "$DEPLOY_IMAGE_ARCHIVE" | awk '{print $1}')"
  if [ "$actual_archive_sha256" != "$DEPLOY_IMAGE_ARCHIVE_SHA256" ]; then
    log "ERROR: immutable image archive hash mismatch."
    exit 1
  fi
fi

# ── Resolve the compose command (plugin `docker compose` or legacy binary) ────
if docker compose version >/dev/null 2>&1; then
  COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=(docker-compose)
else
  log "ERROR: neither 'docker compose' nor 'docker-compose' is installed."
  exit 1
fi

log "repo:   $APP_DIR"
log "commit: $(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
log "compose: ${COMPOSE[*]} -f $COMPOSE_FILE"

# ── Pre-flight: a production .env must exist on the server (never committed) ───
if [ ! -f .env ]; then
  log "ERROR: .env not found in $APP_DIR."
  log "       Generate it once on the server -- never copy a template, whose placeholders"
  log "       startup validation rejects:  python3 scripts/bootstrap_env.py --domain <your-domain>"
  log "       (or: bash deployments/gen_env.sh <your-domain>). Guide: DEPLOYMENT.md"
  exit 1
fi

# ── Load exact CI image, then build/start the stack ────────────────────────────
compose_files=(-f "$COMPOSE_FILE")
image_override=""
if [ -n "$DEPLOY_IMAGE_ARCHIVE" ]; then
  log "loading exact CI app image archive..."
  docker load --input "$DEPLOY_IMAGE_ARCHIVE" >/dev/null
  actual_image_id="$(docker image inspect "$DEPLOY_IMAGE_REF" --format '{{.Id}}' 2>/dev/null || true)"
  if [ "$actual_image_id" != "$DEPLOY_EXPECTED_IMAGE_ID" ]; then
    log "ERROR: loaded app image ID does not match CI evidence."
    log "       expected: $DEPLOY_EXPECTED_IMAGE_ID"
    log "       actual:   ${actual_image_id:-unavailable}"
    exit 1
  fi
  image_override="$(mktemp /tmp/hopefx-compose-image.XXXXXX.yml)"
  trap 'rm -f "$image_override"' EXIT
  printf 'services:\n  app:\n    image: %s\n' "$DEPLOY_IMAGE_REF" > "$image_override"
  compose_files+=(-f "$image_override")
  log "exact CI app image verified: $DEPLOY_IMAGE_REF"
fi

if [ -n "$DEPLOY_IMAGE_ARCHIVE" ]; then
  log "building non-app services and starting containers..."
  # Never pass --build while the immutable app override is active: Compose
  # would rebuild the evidenced service and make the identity check meaningless.
  # shellcheck disable=SC2086
  "${COMPOSE[@]}" "${compose_files[@]}" build trading celery-worker celery-beat alertmanager nginx
  # shellcheck disable=SC2086
  "${COMPOSE[@]}" "${compose_files[@]}" up -d --no-build --remove-orphans $COMPOSE_ARGS
else
  log "building + starting containers (this can take a few minutes on first run)..."
  # shellcheck disable=SC2086
  "${COMPOSE[@]}" "${compose_files[@]}" up -d --build --remove-orphans $COMPOSE_ARGS
fi

# ── Reclaim disk from old image layers ────────────────────────────────────────
log "pruning dangling images..."
docker image prune -f >/dev/null 2>&1 || true

# ── Health check ──────────────────────────────────────────────────────────────
log "waiting for API health at $HEALTH_URL ..."
for i in $(seq 1 "$HEALTH_RETRIES"); do
  if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
    log "✅ healthy after ${i} checks. Deploy complete."
    exit 0
  fi
  sleep 3
done

log "⚠️  health check did NOT pass within ~$((HEALTH_RETRIES * 3))s."
log "    Recent logs:"
"${COMPOSE[@]}" "${compose_files[@]}" logs --tail=80 app 2>/dev/null || true
exit 1
