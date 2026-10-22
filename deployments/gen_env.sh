#!/usr/bin/env bash
# HOPEFX-AI-TRADING — generate ONLY the production .env (no Docker, no TLS, no containers).
# =============================================================================
# Use this when the repo is already cloned and Docker is already installed, and
# you just need a complete, valid .env with fresh secrets.
#
#   bash deployments/gen_env.sh <domain> [--force]
#
# Example:
#   bash deployments/gen_env.sh hopefx.site
#
# This script is a thin wrapper. The single production generator is
# scripts/bootstrap_env.py (A21 item 2, decided 2026-10-22). It does the
# generating, refuses to overwrite an existing .env, and backs up the old one
# on --force. This wrapper adds only:
#   * a verification pass over the result (fails loudly, starts nothing);
#   * .env.paste.txt and .env.paste.min.txt, derived FROM the generated .env, so
#     the secrets in the paste files are the secrets in .env.
#
# .env.paste.txt is the same values with every comment and blank line stripped,
# for pasting into a hosting control panel's "Environment variables" form
# (Hostinger hPanel and similar), which treats every line as a variable name.
# Both paste files contain live secrets and are gitignored; delete them once
# pasted.
#
# Do not hand-edit a generator here. Change scripts/bootstrap_env.py and
# tests/unit/test_vps_env_generators_agree.py together.
# =============================================================================
set -euo pipefail

cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

DOMAIN="${1:-}"
FORCE="${2:-}"

RED='\033[0;31m'; GRN='\033[0;32m'; YEL='\033[0;33m'; NC='\033[0m'
ok()   { echo -e "${GRN}  ✔${NC} $*"; }
warn() { echo -e "${YEL}  ⚠${NC} $*"; }
die()  { echo -e "${RED}  ✘${NC} $*" >&2; exit 1; }

[ -n "$DOMAIN" ] || die "Usage: bash deployments/gen_env.sh <domain> [--force]"
[ -f scripts/bootstrap_env.py ] || die "scripts/bootstrap_env.py not found — are you in the repo root?"
[ -f .env.example ] || die ".env.example not found — are you in the repo root?"
command -v python3 >/dev/null 2>&1 || die "python3 not found."

GEN_ARGS=(--domain "$DOMAIN")
if [ "$FORCE" = "--force" ]; then
  GEN_ARGS+=(--force)
fi

echo
echo "Generating .env for ${DOMAIN} (scripts/bootstrap_env.py) ..."
python3 scripts/bootstrap_env.py "${GEN_ARGS[@]}" || die "bootstrap_env.py did not write a .env. Nothing was started."
chmod 600 .env

env_get() { grep -E "^${1}=" .env | tail -1 | cut -d= -f2- ; }

# ── Self-check: fail loudly rather than hand back a broken .env ──────────────
echo
echo "Verifying ..."
FAIL=0

TOTAL=$(grep -cE '^[A-Z_][A-Z0-9_]*=' .env || true)
ok "${TOTAL} variables written"

if grep -qE '^[A-Z_]+=.*CHANGE_ME' .env; then
  echo -e "${RED}  ✘ placeholders NOT replaced:${NC}"
  grep -nE '^[A-Z_]+=.*CHANGE_ME' .env | sed 's/=.*/=CHANGE_ME…/' | sed 's/^/      /'
  FAIL=1
else
  ok "no CHANGE_ME placeholders remain"
fi

# Whitespace between '=' and '#' is the leak signature: an inline comment left
# as the value (`KEY=   # note`). A '#' with no whitespace is part of the value,
# e.g. ELITE_AM_SLACK=#elite-support is a Slack channel name.
if grep -qE '^[A-Z_]+=[[:space:]]+#' .env; then
  echo -e "${RED}  ✘ inline comment leaked into a value:${NC}"
  grep -nE '^[A-Z_]+=[[:space:]]+#' .env | sed 's/^/      /'
  FAIL=1
else
  ok "no comment-contaminated values"
fi

# scripts/preflight.sh does `set -a; source .env; set +a` — prove that is clean.
SRC_ERR="$(mktemp)"
if ( set -a; . ./.env; set +a ) >/dev/null 2>"$SRC_ERR"; then
  if [ -s "$SRC_ERR" ]; then
    echo -e "${RED}  ✘ 'source .env' produced errors (a value contains a shell metacharacter):${NC}"
    sed 's/^/      /' "$SRC_ERR"; FAIL=1
  else
    ok "'source .env' is clean (scripts/preflight.sh path)"
  fi
else
  echo -e "${RED}  ✘ 'source .env' failed${NC}"; sed 's/^/      /' "$SRC_ERR"; FAIL=1
fi
rm -f "$SRC_ERR"

for v in HOPEFX_MASTER_KEY HOPEFX_ENCRYPTION_KEY DB_ENCRYPTION_KEY; do
  VAL=$(env_get "$v")
  [ ${#VAL} -eq 44 ] && ok "${v} is 44-char base64 (key_manager accepts)" \
    || { echo -e "${RED}  ✘ ${v} wrong length: ${#VAL} (expected 44)${NC}"; FAIL=1; }
done

if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  if docker compose config --quiet >/dev/null 2>&1; then
    ok "docker compose config resolves cleanly"
  else
    warn "docker compose config reported a problem:"
    # `|| true`: advisory. A failing pipeline here must not abort the script
    # after .env is written but before the logins are printed.
    docker compose config --quiet 2>&1 | sed 's/^/      /' | head -5 || true
  fi
fi

echo
if [ "$FAIL" -ne 0 ]; then
  die "The generated .env has problems (listed above). Nothing was started."
fi

# ── Paste-ready copies, derived from the generated .env ──────────────────────
# Only 'KEY=VALUE' lines: no comments, no blanks. Panel forms import line-by-line.
grep -E '^[A-Z_][A-Z0-9_]*=' .env > .env.paste.txt
chmod 600 .env.paste.txt
PASTE_N=$(wc -l < .env.paste.txt | tr -d ' ')
if grep -qE '^[^A-Z_]' .env.paste.txt; then
  die ".env.paste.txt contains a non-variable line — refusing to hand over a broken paste file."
fi
ok ".env.paste.txt written (${PASTE_N} KEY=VALUE lines, no comments)"

# ── Minimal set ───────────────────────────────────────────────────────────────
# The smallest set that still boots. Mirrors _MINIMAL in scripts/bootstrap_env.py
# and is read from the generated .env, so the values match the full file.
_MIN_KEYS="APP_ENV APP_BASE_URL HOPEFX_DOMAIN ALLOWED_ORIGINS
SECURITY_JWT_SECRET CONFIG_ENCRYPTION_KEY DB_ENCRYPTION_KEY HOPEFX_KILL_SWITCH_TOKEN CRYPTO_WEBHOOK_SECRET
POSTGRES_USER POSTGRES_PASSWORD REDIS_PASSWORD GRAFANA_ADMIN_PASSWORD
HOPEFX_MASTER_KEY HOPEFX_ENCRYPTION_KEY CONFIG_SALT
BOOTSTRAP_SUPERADMIN_PASSWORD BOOTSTRAP_ADMIN_PASSWORD BOOTSTRAP_TRADER_PASSWORD"
: > .env.paste.min.txt
for k in $_MIN_KEYS; do
  line=$(grep -E "^${k}=" .env | head -1 || true)
  [ -n "$line" ] && echo "$line" >> .env.paste.min.txt
done
chmod 600 .env.paste.min.txt
MIN_N=$(wc -l < .env.paste.min.txt | tr -d ' ')
if grep -qE '^[^A-Z_]' .env.paste.min.txt; then
  die ".env.paste.min.txt contains a non-variable line — refusing to hand over a broken file."
fi
ok ".env.paste.min.txt written (${MIN_N} lines — minimum needed to boot)"

echo "=============================================================="
ok ".env generated successfully — mode $(stat -c '%a' .env 2>/dev/null || echo 600)"
echo "=============================================================="
echo
echo "  For a hosting PANEL (Hostinger hPanel) Environment form, paste this file"
echo "  — it has no comment lines, so no \"Invalid variable name\" rows:"
echo "      cat .env.paste.txt"
echo "  Delete it once pasted:  rm .env.paste.txt"
echo
echo "  SAVE THESE LOGINS NOW — they are only in .env:"
echo "    superadmin@hopefx.io   $(env_get BOOTSTRAP_SUPERADMIN_PASSWORD)"
echo "    admin@hopefx.io        $(env_get BOOTSTRAP_ADMIN_PASSWORD)"
echo "    trader@hopefx.io       $(env_get BOOTSTRAP_TRADER_PASSWORD)"
echo
echo "  Optional — the AI assistant returns stub answers until you set a key:"
echo "    edit .env and set ANTHROPIC_API_KEY=...  (or LLM_BACKEND=openai + OPENAI_API_KEY=...)"
echo
echo "  Next:  docker compose up -d --build  &&  docker compose ps"
echo
