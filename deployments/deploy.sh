#!/usr/bin/env bash
# HOPEFX-AI-TRADING — immutable VPS deploy script (runs ON the server)
# =============================================================================
# The workflow supplies DEPLOY_COMMIT only after verifying a successful CI run.
# This script verifies that identity again and keeps the last healthy compose
# state and image IDs (content digests) for safe rollback.
#
# It rebuilds and (re)starts the Docker stack, then health-checks the API.
# Idempotent and safe to re-run.
#
# Env overrides (optional):
#   COMPOSE_FILE   compose file to use            (default: docker-compose.yml)
#   HEALTH_URL     health endpoint to poll        (default: http://localhost:8000/api/health/live)
#   HEALTH_RETRIES how many 3s polls before fail  (default: 40  → ~2 min)
#   COMPOSE_ARGS   extra args, e.g. a subset of services or a --profile
#   DEPLOY_STATE_DIR durable state location (default: ~/.local/state/hopefx)
# =============================================================================
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml}"
HEALTH_URL="${HEALTH_URL:-http://localhost:8000/api/health/live}"
HEALTH_RETRIES="${HEALTH_RETRIES:-40}"
COMPOSE_ARGS="${COMPOSE_ARGS:-}"
DEPLOY_COMMIT="${DEPLOY_COMMIT:-}"
STATE_ROOT="${DEPLOY_STATE_DIR:-${XDG_STATE_HOME:-${HOME:-/var/lib}/.local/state}/hopefx}"
KNOWN_GOOD="$STATE_ROOT/known-good"

log() { echo "[deploy $(date -u +%H:%M:%S)] $*"; }
fail() { log "ERROR: $*" >&2; exit 1; }

# ── Resolve the compose command (plugin `docker compose` or legacy binary) ────
if docker compose version >/dev/null 2>&1; then
  COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
  COMPOSE=(docker-compose)
else
  fail "neither 'docker compose' nor 'docker-compose' is installed."
fi

# The release workflow verifies the CI run; the server verifies the selected
# object and checkout identity again so a stale/mutable branch cannot deploy.
[[ "$DEPLOY_COMMIT" =~ ^[0-9a-fA-F]{40}$ ]] || \
  fail "DEPLOY_COMMIT must be the 40-character SHA verified by CI."
DEPLOY_COMMIT="$(printf '%s' "$DEPLOY_COMMIT" | tr '[:upper:]' '[:lower:]')"
git cat-file -e "${DEPLOY_COMMIT}^{commit}" 2>/dev/null || \
  fail "verified commit $DEPLOY_COMMIT is not present in this checkout."
ACTUAL_COMMIT="$(git rev-parse HEAD)"
[[ "$ACTUAL_COMMIT" == "$DEPLOY_COMMIT" ]] || \
  fail "checkout identity $ACTUAL_COMMIT differs from verified commit $DEPLOY_COMMIT."

snapshot_state() {
  local ids_file="$1" label="$2" generation tmp release_dir id service image_id rollback_tag
  generation="$(date -u +%Y%m%dT%H%M%SZ)-${DEPLOY_COMMIT:0:12}-$$"
  tmp="$STATE_ROOT/.release-${generation}.tmp"
  release_dir="$STATE_ROOT/release-${generation}"
  rm -rf "$tmp"
  mkdir -p "$tmp"
  cp -- "$COMPOSE_FILE" "$tmp/compose.yml" || { rm -rf "$tmp"; return 1; }
  printf 'commit=%s\ncompose_sha256=%s\ncaptured_as=%s\ncaptured_at=%s\n' \
    "$ACTUAL_COMMIT" "$(sha256sum "$COMPOSE_FILE" | awk '{print $1}')" "$label" \
    "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$tmp/metadata"
  printf 'services:\n' > "$tmp/override.yml"
  : > "$tmp/image-digests.tsv"
  while IFS= read -r id; do
    [ -n "$id" ] || continue
    service="$(docker inspect -f '{{ index .Config.Labels "com.docker.compose.service" }}' "$id")"
    [[ "$service" =~ ^[a-zA-Z0-9][a-zA-Z0-9_-]*$ ]] || { rm -rf "$tmp"; return 1; }
    image_id="$(docker inspect -f '{{.Image}}' "$id")"
    [[ "$image_id" =~ ^sha256:[0-9a-f]{64}$ ]] || { rm -rf "$tmp"; return 1; }
    rollback_tag="hopefx-rollback-${generation}-${service}:known-good"
    docker image tag "$image_id" "$rollback_tag" || { rm -rf "$tmp"; return 1; }
    printf '  %s:\n    image: %s\n' "$service" "$rollback_tag" >> "$tmp/override.yml"
    printf '%s\t%s\t%s\n' "$service" "$image_id" "$rollback_tag" >> "$tmp/image-digests.tsv"
  done < "$ids_file"
  [ -s "$tmp/image-digests.tsv" ] || { rm -rf "$tmp"; return 1; }
  mv "$tmp" "$release_dir"
  ln -s "$(basename "$release_dir")" "$STATE_ROOT/.known-good-${generation}"
  mv -Tf "$STATE_ROOT/.known-good-${generation}" "$KNOWN_GOOD"
  log "recorded $label known-good state at $KNOWN_GOOD (compose/image digests saved)"
}

capture_running_state() {
  local ids_file="$STATE_ROOT/.running-ids-$$"
  if ! "${COMPOSE[@]}" -f "$COMPOSE_FILE" ps -q > "$ids_file"; then
    rm -f "$ids_file"
    return 1
  fi
  if [ ! -s "$ids_file" ]; then
    rm -f "$ids_file"
    return 2
  fi
  snapshot_state "$ids_file" "$1"
  local result=$?
  rm -f "$ids_file"
  return "$result"
}

wait_for_health() {
  log "waiting for API health at $HEALTH_URL ..."
  for i in $(seq 1 "$HEALTH_RETRIES"); do
    if curl -fsS "$HEALTH_URL" >/dev/null 2>&1; then
      log "healthy after ${i} checks"
      return 0
    fi
    sleep 3
  done
  return 1
}

rollback_known_good() {
  [ -d "$KNOWN_GOOD" ] || { log "no prior known-good state exists"; return 1; }
  log "rolling back to $(grep '^commit=' "$KNOWN_GOOD/metadata" || echo 'unknown commit')"
  # Saved compose restores configuration; override restores exact image IDs.
  # --no-build prevents a mutable rebuild during rollback.
  # shellcheck disable=SC2086
  "${COMPOSE[@]}" --project-directory "$APP_DIR" -f "$KNOWN_GOOD/compose.yml" \
    -f "$KNOWN_GOOD/override.yml" up -d --no-build --remove-orphans $COMPOSE_ARGS
  wait_for_health
}

log "repo:   $APP_DIR"
log "commit: $(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
log "compose: ${COMPOSE[*]} -f $COMPOSE_FILE"

# ── Pre-flight: production .env must exist on the server (never committed) ───
if [ ! -f .env ]; then
  fail ".env not found in $APP_DIR. Generate it on the server; never copy a template."
fi
mkdir -p "$STATE_ROOT"

# Preserve the currently running stack before replacing it. First install has
# no rollback target; later installs fail closed if their snapshot is unsafe.
if [ -e "$KNOWN_GOOD" ]; then
  [ -f "$KNOWN_GOOD/compose.yml" ] && [ -f "$KNOWN_GOOD/override.yml" ] && \
    [ -f "$KNOWN_GOOD/image-digests.tsv" ] || fail "known-good state is incomplete"
else
  if capture_running_state "pre-candidate"; then :; else
    result=$?
    [ "$result" -eq 2 ] || fail "could not snapshot existing compose/image state"
    log "no running stack found; initial deployment has no rollback history"
  fi
fi

# ── Build and start the exact checked-out candidate ───────────────────────────
log "building + starting containers for verified commit (no mutable pull tag)..."
# shellcheck disable=SC2086
"${COMPOSE[@]}" -f "$COMPOSE_FILE" up -d --build --remove-orphans $COMPOSE_ARGS

if ! wait_for_health; then
  log "health check failed within ~$((HEALTH_RETRIES * 3))s; candidate logs follow"
  "${COMPOSE[@]}" -f "$COMPOSE_FILE" logs --tail=80 app 2>/dev/null || true
  if rollback_known_good; then
    log "rollback completed and last known-good state is healthy"
  else
    log "rollback failed or no known-good state exists"
  fi
  exit 1
fi

# A healthy candidate becomes rollback material only after immutable state is
# durably recorded; otherwise do not claim a successful release gate.
capture_running_state "candidate" || fail "healthy candidate state could not be recorded"
log "deploy complete for verified commit $ACTUAL_COMMIT"
