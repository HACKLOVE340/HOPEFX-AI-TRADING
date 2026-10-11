#!/usr/bin/env bash
# Fail-closed rollback state backup/restore helper. No broker, secret, or production access.
set -euo pipefail
umask 077

STATE_ROOT="${DEPLOY_STATE_DIR:-${XDG_STATE_HOME:-${HOME:-/var/lib}/.local/state}/hopefx}"
KNOWN_GOOD="$STATE_ROOT/known-good"
BACKUP_DIR="$STATE_ROOT/backups"
LOCK="$STATE_ROOT/deploy.lock"
log() { printf '[rollback-state] %s\n' "$*"; }
fail() { log "ERROR: $*" >&2; exit 1; }

mkdir -p "$STATE_ROOT"
chmod 700 "$STATE_ROOT"
[[ "$(stat -c '%a' "$STATE_ROOT" 2>/dev/null || true)" == "700" ]] || fail "state directory must be mode 700"
exec 8>"$LOCK"
chmod 600 "$LOCK"
if [[ "${ROLLBACK_STATE_LOCK_HELD:-0}" != "1" ]]; then
  flock -n 8 || fail "another deployment or rollback operation is already running"
fi

validate_state() {
  [[ -L "$KNOWN_GOOD" ]] || fail "known-good must be an atomic symlink"
  local target release metadata compose override digests service image tag expected
  target="$(readlink "$KNOWN_GOOD")"
  [[ "$target" != /* && "$target" != *..* ]] || fail "known-good symlink escapes state directory"
  release="$STATE_ROOT/$target"
  [[ -d "$release" && -f "$release/metadata" && -f "$release/compose.yml" && -f "$release/override.yml" && -f "$release/image-digests.tsv" ]] || fail "known-good state is incomplete"
  [[ "$(stat -c '%a' "$release" 2>/dev/null || true)" == "700" ]] || fail "release directory must be mode 700"
  local file
  for file in compose.yml override.yml image-digests.tsv metadata; do
    [[ "$(stat -c '%a' "$release/$file" 2>/dev/null || true)" == "600" ]] || fail "release files must be mode 600"
  done
  grep -Eq '^commit=[0-9a-f]{40}$' "$release/metadata" || fail "known-good metadata has no verified commit"
  expected="$(grep '^compose_sha256=' "$release/metadata" | cut -d= -f2-)"
  [[ "$expected" =~ ^[0-9a-f]{64}$ ]] || fail "known-good metadata has no compose digest"
  [[ "$(sha256sum "$release/compose.yml" | awk '{print $1}')" == "$expected" ]] || fail "known-good compose digest mismatch"
  [[ -s "$release/image-digests.tsv" ]] || fail "known-good image digest inventory is empty"
  while IFS=$'\t' read -r service image tag; do
    [[ "$service" =~ ^[a-zA-Z0-9][a-zA-Z0-9_-]*$ && "$image" =~ ^sha256:[0-9a-f]{64}$ && "$tag" == *:known-good ]] || fail "malformed known-good image inventory"
    grep -Fq "    image: $tag" "$release/override.yml" || fail "override does not match image inventory"
  done < "$release/image-digests.tsv"
}

backup_state() {
  validate_state
  mkdir -p "$BACKUP_DIR"
  chmod 700 "$BACKUP_DIR"
  local stamp archive tmp target
  stamp="$(date -u +%Y%m%dT%H%M%SZ)"
  archive="$BACKUP_DIR/known-good-${stamp}.tar.gz"
  tmp="$archive.tmp"
  target="$(readlink "$KNOWN_GOOD")"
  tar -C "$STATE_ROOT" -czf "$tmp" "$target"
  sha256sum "$tmp" > "$tmp.sha256"
  chmod 600 "$tmp" "$tmp.sha256"
  mv -f "$tmp" "$archive"
  sha256sum "$archive" > "$archive.sha256"
  chmod 600 "$archive" "$archive.sha256"
  rm -f "$tmp.sha256"
  log "backup=$archive sha256=$(cut -d' ' -f1 "$archive.sha256")"
}

restore_state() {
  local archive="${1:-}"
  [[ -n "$archive" && -f "$archive" && -f "$archive.sha256" ]] || fail "restore requires archive and adjacent .sha256 manifest"
  (cd "$(dirname "$archive")" && sha256sum -c "$(basename "$archive.sha256")" >/dev/null) || fail "backup checksum verification failed"
  local tmp restored
  tmp="$STATE_ROOT/.restore.$$.tmp"
  restored="$STATE_ROOT/release-restored-$(date -u +%Y%m%dT%H%M%SZ)-$$"
  rm -rf "$tmp"
  mkdir -p "$tmp"
  tar -tzf "$archive" | while IFS= read -r entry; do
    [[ "$entry" != /* && "$entry" != *..* ]] || { echo "unsafe archive path" >&2; exit 1; }
  done
  tar -C "$tmp" --no-same-owner -xzf "$archive"
  local source
  source="$(find "$tmp" -mindepth 1 -maxdepth 1 -type d -print -quit)"
  [[ -n "$source" ]] || fail "backup contains no release directory"
  mv "$source" "$restored"
  chmod 700 "$restored"
  chmod 600 "$restored"/*
  ln -s "$(basename "$restored")" "$STATE_ROOT/.known-good-restore-$$"
  mv -Tf "$STATE_ROOT/.known-good-restore-$$" "$KNOWN_GOOD"
  rm -rf "$tmp"
  validate_state
  log "restored=$KNOWN_GOOD"
}

prune_state() {
  local keep="${1:-5}"
  [[ "$keep" =~ ^[1-9][0-9]*$ ]] || fail "retention count must be a positive integer"
  mapfile -t releases < <(find "$STATE_ROOT" -mindepth 1 -maxdepth 1 -type d -name 'release-*' -printf '%f\n' | sort -r)
  local index name
  for index in "${!releases[@]}"; do
    (( index < keep )) && continue
    name="${releases[$index]}"
    [[ "$name" != "$(readlink "$KNOWN_GOOD" 2>/dev/null || true)" ]] && rm -rf -- "$STATE_ROOT/$name"
  done
}

case "${1:-verify}" in
  verify) validate_state; log "verified=$KNOWN_GOOD" ;;
  backup) backup_state ;;
  restore) restore_state "${2:-}" ;;
  prune) prune_state "${2:-5}" ;;
  *) fail "usage: $0 verify|backup|restore ARCHIVE|prune COUNT" ;;
esac
