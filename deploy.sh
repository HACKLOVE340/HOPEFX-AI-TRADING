#!/usr/bin/env bash
# =============================================================================
# HOPEFX AI Trading - VPS deployment entry point (repository root)
# =============================================================================
# This file used to be a GoDaddy-era script that prompted for every secret,
# wrote them unquoted, generated no DB_ENCRYPTION_KEY, and relied on
# `--scale nginx=0`. It is superseded by deployments/vps_bootstrap.sh, which
# this file now delegates to so there is one supported path.
#
# Usage:
#   Fresh server (DNS A record already points at it, run as root):
#     bash deploy.sh your-domain.com you@example.com
#
#   Existing deployment (rebuild and restart the stack from this checkout):
#     bash deploy.sh --update
# =============================================================================
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
    sed -n '3,16p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

if [[ $# -eq 1 && "$1" == "--update" ]]; then
    exec bash "$APP_DIR/deployments/deploy.sh"
fi

if [[ $# -ne 2 ]]; then
    usage
    exit 2
fi

DOMAIN="$1"
EMAIL="$2"
if [[ ! -f "$APP_DIR/deployments/vps_bootstrap.sh" ]]; then
    echo "[deploy] deployments/vps_bootstrap.sh is missing from $APP_DIR. Re-clone the repository." >&2
    exit 1
fi
exec bash "$APP_DIR/deployments/vps_bootstrap.sh" "$DOMAIN" "$EMAIL"
