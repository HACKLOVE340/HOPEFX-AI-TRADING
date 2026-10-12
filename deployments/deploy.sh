#!/usr/bin/env bash
# HOPEFX-AI-TRADING — immutable VPS deploy script (runs ON the server)
# =============================================================================
# Called by .github/workflows/deploy.yml over SSH after it checks out the
# requested commit SHA, or run manually:  bash deployments/deploy.sh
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
#   DEPLOY_STATE_DIR durable state location (default: ~/.local/state/hopefx)
# =============================================================================
set -euo pipefail
umask 077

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
DEPLOY_COMMIT="${DEPLOY_COMMIT:-}"
STATE_ROOT="${DEPLOY_STATE_DIR:-${XDG_STATE_HOME:-${HOME:-/var/lib}/.local/state}/hopefx}"
KNOWN_GOOD="$STATE_ROOT/known-good"
STATE_LOCK="$STATE_ROOT/deploy.lock"
STATE_TOOL="$APP_DIR/scripts/rollback_state.sh"
RELEASE_RETENTION="${RELEASE_RETENTION:-5}"

log() { echo "[deploy $(date -u +%H:%M:%S)] $*"; }
fail() { log "ERROR: $*" >&2; exit 1; }

[[ "$RELEASE_RETENTION" =~ ^[1-9][0-9]*$ ]] || fail "RELEASE_RETENTION must be a positive integer"
mkdir -p "$STATE_ROOT"
chmod 700 "$STATE_ROOT"
[[ "$(stat -c '%a' "$STATE_ROOT" 2>/dev/null || true)" == "700" ]] || fail "deployment state directory must be mode 700"
exec 9>"$STATE_LOCK"
chmod 600 "$STATE_LOCK"
flock -n 9 || fail "another deployment or rollback operation is already running"
[[ -x "$STATE_TOOL" ]] || fail "rollback state tool is missing or not executable: $STATE_TOOL"
export ROLLBACK_STATE_LOCK_HELD=1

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

if [[ -n "${DEPLOY_SHA:-}" ]]; then
  if [[ ! "$DEPLOY_SHA" =~ ^[0-9a-f]{40}$ ]]; then
    log "ERROR: DEPLOY_SHA must be a 40-character lowercase commit SHA."
    exit 1
  fi
  actual_sha="$(git rev-parse HEAD 2>/dev/null || true)"
  if [[ "$actual_sha" != "$DEPLOY_SHA" ]]; then
    log "ERROR: checkout $actual_sha does not match DEPLOY_SHA $DEPLOY_SHA."
    exit 1
  fi
fi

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
  local ids_file="$1" label="$2" generation tmp release_dir id service image_id rollback_tag old_target
  old_target="$(readlink "$KNOWN_GOOD" 2>/dev/null || true)"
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
  chmod 700 "$release_dir"
  chmod 600 "$release_dir"/*
  ln -s "$(basename "$release_dir")" "$STATE_ROOT/.known-good-${generation}"
  mv -Tf "$STATE_ROOT/.known-good-${generation}" "$KNOWN_GOOD"
  if ! "$STATE_TOOL" verify >/dev/null || ! "$STATE_TOOL" prune "$RELEASE_RETENTION" >/dev/null; then
    rm -f "$KNOWN_GOOD"
    if [ -n "$old_target" ]; then
      ln -s "$old_target" "$STATE_ROOT/.known-good-revert-${generation}"
      mv -Tf "$STATE_ROOT/.known-good-revert-${generation}" "$KNOWN_GOOD"
    fi
    rm -rf "$release_dir"
    return 1
  fi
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
  "$STATE_TOOL" verify >/dev/null || { log "known-good state failed verification"; return 1; }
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
# Validate the candidate's executable runtime contract before Compose can build,
# create, or replace a container. The verifier emits an audit artifact and exits
# non-zero on an unknown or weakened control; there is intentionally no bypass.
python3 "$APP_DIR/deployments/runtime_verify.py" \
  --compose "$APP_DIR/$COMPOSE_FILE" \
  --compose-service app \
  --compose-service trading \
  --compose-service celery-worker \
  --compose-service celery-beat \
  --deploy-script "$APP_DIR/deployments/deploy.sh" \
  --output "$STATE_ROOT/preflight.json" \
  >/dev/null || fail "runtime preflight refused candidate; evidence: $STATE_ROOT/preflight.json"

# Preserve the currently running stack before replacing it. First install has
# no rollback target; later installs fail closed if their snapshot is unsafe.
if [ -L "$KNOWN_GOOD" ] || [ -e "$KNOWN_GOOD" ]; then
  [ -f "$KNOWN_GOOD/compose.yml" ] && [ -f "$KNOWN_GOOD/override.yml" ] && \
    [ -f "$KNOWN_GOOD/image-digests.tsv" ] || fail "known-good state is incomplete"
  "$STATE_TOOL" backup >/dev/null || fail "could not create verified backup of current known-good state"
else
  if capture_running_state "pre-candidate"; then :; else
    result=$?
    [ "$result" -eq 2 ] || fail "could not snapshot existing compose/image state"
    [ "${ALLOW_INITIAL_DEPLOY:-0}" = "1" ] || fail "refusing first deployment without rollback history; set ALLOW_INITIAL_DEPLOY=1 only for an approved isolated bootstrap"
    log "approved isolated initial deployment: no running stack or rollback history"
  fi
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
