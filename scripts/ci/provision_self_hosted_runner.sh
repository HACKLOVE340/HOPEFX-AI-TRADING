#!/usr/bin/env bash
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
#
# Provision a self-hosted GitHub Actions runner for HACKLOVE340/HOPEFX-AI-TRADING.
#
# WHY THIS EXISTS. `gates-self-hosted.yml` is the gate of record: it runs the gate sweep, the
# lint/format check at the pinned ruff version, and the migration chain on a real PostgreSQL service.
# Since before this repository's audit baseline, no GitHub-hosted job on this account has started --
# every run ends one to three seconds after creation with `runner_name: ""`, the signature the
# runbook records for "recent account payments have failed" -- and no self-hosted machine has ever
# been registered with the `hopefx` label. So every green claim in this project is local-by-
# declaration, and the person who can change that is the account owner, on a machine, in about ten
# minutes. This script is those ten minutes, written down once.
#
# WHAT IT WILL NOT DO.
#   * It will not report success without the runner answering the API. `config.sh` exiting 0 means a
#     directory was configured, not that a machine registered; the verification step is the last
#     command and its output is the evidence.
#   * It will not run on a machine that fails `scripts/ci/runner_preflight.py`. That script holds the
#     minimums (CPU, RAM, disk, and the presence of `data/XAUUSD_40Y.csv`); they are not duplicated
#     here, because a second copy of a number is a second copy that can be wrong.
#   * It will not install the systemd unit without root, and will not pretend to: pass `--no-systemd`
#     to get the manual `runsvc.sh` line instead.
#   * It will not fabricate a registration token. Either `gh` can mint one for this repo, or the
#     operator pastes one from Settings → Actions → Runners.
#
# USAGE
#   HOPEFX_RUNNER_TOKEN=... sudo -E bash scripts/ci/provision_self_hosted_runner.sh --dry-run
#   sudo -E bash scripts/ci/provision_self_hosted_runner.sh
#
# The token is a *registration* token (single-use, ~1 hour lifetime), not a PAT. It is passed to
# `config.sh` as an argument because that is the only interface the runner offers; on a shared machine
# that means it is briefly visible in `ps`. Bounded and single-use, so this is noted rather than
# solved -- do not paste a long-lived PAT here to "fix" that.

set -euo pipefail

REPO="${HOPEFX_RUNNER_REPO:-HACKLOVE340/HOPEFX-AI-TRADING}"
LABEL="${HOPEFX_RUNNER_LABEL:-hopefx}"
# Pinned, because `latest` means the binary under a security review changes between two runs of the
# same script. The runner self-updates afterwards if GitHub pushes a newer one; that is a different
# tradeoff and the owner's to make, not a side effect of a URL that never resolves the same way twice.
RUNNER_VERSION="${HOPEFX_RUNNER_VERSION:-2.321.1}"
ARCH="${HOPEFX_RUNNER_ARCH:-x64}"
INSTALL_DIR="${HOPEFX_RUNNER_DIR:-/opt/hopefx-runner}"
WORK_DIR="${HOPEFX_RUNNER_WORK:-_work}"
SERVICE_NAME="${HOPEFX_RUNNER_SERVICE:-hopefx-runner}"
DRY_RUN=0
WITH_SYSTEMD=1
VERIFY_SHA=1

usage() {
  # The header comment IS the documentation; printing it beats maintaining a second copy that will
  # disagree with the script the first time one of them changes.
  sed -n '/^# WHY THIS EXISTS/,/^set -euo/p' "$0" | sed 's/^# \{0,1\}//;/^set -euo/d'
  exit 2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --no-systemd) WITH_SYSTEMD=0; shift ;;
    --dir) INSTALL_DIR="$2"; shift 2 ;;
    --token) usage ;;  # never accept a secret on the command line; see the note above
    -h|--help) usage ;;
    *) echo "unknown argument: $1" >&2; usage ;;
  esac
done

log() { printf '%s\n' "$*"; }
step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
run() {
  if [[ "$DRY_RUN" == 1 ]]; then
    printf '    [dry-run] %s\n' "$*"
  else
    eval "$@"
  fi
}

die() { printf '\nREFUSED: %s\n' "$*" >&2; exit 1; }

# ── 1. the machine, before the download ──────────────────────────────────────────────────────────
step "Checking this machine against the repository's own minimums"
PREFLIGHT="python3 scripts/ci/runner_preflight.py"
if [[ ! -f scripts/ci/runner_preflight.py ]]; then
  die "run this from the repository root (scripts/ci/runner_preflight.py not found)"
fi
if [[ "$DRY_RUN" == 1 ]]; then
  printf '    [dry-run] %s\n' "$PREFLIGHT"
else
  $PREFLIGHT || die "this machine does not meet the minimums; see docs/runbooks/ci-self-hosted-runner.md"
fi

command -v curl >/dev/null 2>&1 || die "curl is required"
command -v tar >/dev/null 2>&1 || die "tar is required"

# ── 2. the registration token ────────────────────────────────────────────────────────────────────
step "Obtaining a registration token"
TOKEN="${HOPEFX_RUNNER_TOKEN:-}"
if [[ -z "$TOKEN" ]]; then
  if command -v gh >/dev/null 2>&1; then
    log "  HOPEFX_RUNNER_TOKEN not set; asking gh for one (needs repo admin on $REPO)"
    if [[ "$DRY_RUN" == 1 ]]; then
      printf '    [dry-run] gh api -X POST "repos/%s/actions/runners/registration-token" --jq .token\n' "$REPO"
      TOKEN="DRYRUN"
    elif TOKEN_JSON=$(gh api -X POST "repos/$REPO/actions/runners/registration-token" \
      --jq '.token' 2>/tmp/hopefx-runner-token.err); then
      TOKEN="$TOKEN_JSON"
    else
      # 403 "Resource not accessible by integration" is the expected answer from an Actions-owned
      # token, which is why the operator's own token or the Settings page is the documented path.
      die "gh could not mint a registration token: $(head -c 200 /tmp/hopefx-runner-token.err).
       Set HOPEFX_RUNNER_TOKEN from Settings → Actions → Runners → New runner → (Linux) copy token."
    fi
  else
    die "no gh and no HOPEFX_RUNNER_TOKEN; paste the token from Settings → Actions → Runners"
  fi
else
  log "  using HOPEFX_RUNNER_TOKEN from the environment"
fi

# ── 3. the binary, verified ──────────────────────────────────────────────────────────────────────
step "Downloading actions-runner-linux-${ARCH}-${RUNNER_VERSION}"
BASE="https://github.com/actions/runner/releases/download/v${RUNNER_VERSION}"
TARBALL="actions-runner-linux-x64-${RUNNER_VERSION}.tar.gz"
[[ "$ARCH" == "arm64" ]] && TARBALL="actions-runner-linux-arm64-${RUNNER_VERSION}.tar.gz"
TARBALL_PATH="/tmp/$TARBALL"

run "curl -fsSL -o $TARBALL_PATH '$BASE/$TARBALL'"
if [[ "$VERIFY_SHA" == 1 ]]; then
  # The .sha GitHub publishes is served by the same host over the same TLS session, so this is not a
  # defence against a compromised github.com. It is a defence against a truncated download, a proxy
  # that substituted something, and a pin that silently stopped matching -- all of which are worth
  # five lines on a machine that is about to be allowed to run this repository's code.
  step "Verifying the checksum"
  if [[ "$DRY_RUN" == 1 ]]; then
    printf '    [dry-run] curl -fsSL %s.sha | sha256sum -c -\n' "$BASE/$TARBALL"
  elif EXPECTED=$(curl -fsSL "$BASE/$TARBALL.sha" 2>/dev/null | tr -d '[:space:]'); then
    ACTUAL=$(sha256sum "$TARBALL_PATH" | cut -d' ' -f1)
    if [[ "$EXPECTED" != "$ACTUAL" ]]; then
      die "checksum mismatch for $TARBALL (expected ${EXPECTED:0:16}…, got ${ACTUAL:0:16}…).
       Version ${RUNNER_VERSION} may not exist for this asset name; set HOPEFX_RUNNER_VERSION."
    fi
    log "  checksum matches: $ACTUAL"
  else
    die "could not fetch $TARBALL.sha to verify the download. Set HOPEFX_VERIFY_SHA=0 only if you
       have verified the file another way and know why the published checksum is unreachable."
  fi
fi

# ── 4. install and configure ─────────────────────────────────────────────────────────────────────
step "Installing into $INSTALL_DIR"
run "mkdir -p '$INSTALL_DIR'"
run "tar -xzf '$TARBALL_PATH' -C '$INSTALL_DIR'"
run "chown -R \"\$(id -un)\" '$INSTALL_DIR'"

step "Registering with label '$LABEL'"
# Token via a 0600 file, deleted immediately: it still reaches config.sh as an argument (that
# interface exists and only that interface), but it never lands in this shell's history, in a
# dropped world-readable temp file, or in the log of whatever supervises this script.
if [[ "$DRY_RUN" == 1 ]]; then
  printf '    [dry-run] ./config.sh --url https://github.com/%s --token <redacted> --labels %s --unattended --replace --work %s\n' \
    "$REPO" "$LABEL" "$WORK_DIR"
else
  (
    umask 077
    printf '%s' "$TOKEN" > /tmp/.hopefx-runner-token
  )
  trap 'rm -f /tmp/.hopefx-runner-token' EXIT
  (
    cd "$INSTALL_DIR"
    TOKEN_VALUE="$(cat /tmp/.hopefx-runner-token)"
    ./config.sh --url "https://github.com/$REPO" \
      --token "$TOKEN_VALUE" \
      --labels "$LABEL" \
      --unattended --replace --work "$WORK_DIR"
  )
  rm -f /tmp/.hopefx-runner-token
  trap - EXIT
fi

# ── 5. the service ───────────────────────────────────────────────────────────────────────────────
step "Installing the systemd unit"
UNIT="/etc/systemd/system/${SERVICE_NAME}.service"
if [[ "$WITH_SYSTEMD" == 1 && "$DRY_RUN" == 0 && "$(id -u)" != 0 ]]; then
  die "writing $UNIT needs root. Re-run with sudo -E, or pass --no-systemd and start it by hand:
       cd $INSTALL_DIR && ./runsvc.sh"
fi
UNIT_BODY="[Unit]
Description=HOPEFX CI runner (${LABEL}) on ${REPO}
Documentation=file:docs/runbooks/ci-self-hosted-runner.md
After=network-online.target
Wants=network-online.target

[Service]
User=$(id -un)
WorkingDirectory=${INSTALL_DIR}
ExecStart=${INSTALL_DIR}/runsvc.sh
ExecStop=${INSTALL_DIR}/runsvc.sh stop
ExecStartPost=${INSTALL_DIR}/runsvc.sh status
KillMode=mixed
TimeoutStopSec=120
Restart=on-failure
RestartSec=10
# The sweep runs the whole gate set with real servers; a runner that is OOM-killed mid-job reads as
# a flaky test, so the memory accounting is left visible to the journal rather than hidden by a
# hard limit that would kill it silently.
StandardOutput=journal
StandardError=journal
SyslogIdentifier=${SERVICE_NAME}

[Install]
WantedBy=multi-user.target"

if [[ "$DRY_RUN" == 1 ]]; then
  printf '    [dry-run] write %s and: systemctl enable --now %s\n' "$UNIT" "$SERVICE_NAME"
  printf '\n[dry-run] planned unit:\n%s\n' "$UNIT_BODY"
else
  printf '%s\n' "$UNIT_BODY" > "$UNIT"
  systemctl daemon-reload
  systemctl enable --now "$SERVICE_NAME"
  ACTIVE=$(systemctl is-active "$SERVICE_NAME" 2>/dev/null || true)
  log "  service state: ${ACTIVE:-unknown} (check: systemctl status $SERVICE_NAME)"
fi

# ── 6. verification, which is the only part that counts ──────────────────────────────────────────
step "Verifying the registration rather than assuming it"
# Read the guidance verbatim (quoted delimiter: no expansion, no backslash consumption -- the jq
# program below must survive exactly as printed, because the operator copy-pastes it) and substitute
# only the repository slug.
IFS= read -r -d '' verify_guidance <<'VERIFY_EOF' || true
  The config step cannot tell you a machine registered. Ask GitHub, and read the answer:

    gh api repos/@REPO@/actions/runners \
      --jq '.runners[] | "\(.name)  labels=[\(.labels|map(.name)|join(","))]  status=\(.status)  busy=\(.busy)"'

  # then push something, or re-run the failing one:
    gh workflow run gates-self-hosted.yml --ref "$(git rev-parse --abbrev-ref HEAD)"
    gh run list --workflow gates-self-hosted.yml --limit 3

  A run whose job you are reading about must show a runner_name in:

    gh api repos/@REPO@/actions/jobs/<job-id> --jq .runner_name

  An empty string there means no machine executed it -- which is the state this script exists to end,
  and the state every "passed" in this repository's docs currently has to be read against.
VERIFY_EOF
log "${verify_guidance//@REPO@/$REPO}"


if [[ "$DRY_RUN" == 1 ]]; then
  step "dry run complete — nothing was installed, downloaded, or registered"
fi
