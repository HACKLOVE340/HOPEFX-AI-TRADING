# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""deployments/vps_bootstrap.sh must start the nginx it issues certificates through.

The script takes a bare Ubuntu server to a TLS-secured stack. Its step 7 runs
``docker compose up -d --build``, then ``certbot certonly --webroot -w
/var/www/certbot`` -- an HTTP-01 challenge that only succeeds if something
serves that directory on port 80. In this stack that is the ``nginx`` service.

``docker-compose.yml`` later moved nginx behind the ``standalone-proxy``
profile (so it stays out of the way on hosts where Traefik owns 80/443 --
``test_nginx_is_not_started_by_default.py``). The bootstrap was not updated.
Measured 2026-10-01 against the real compose file and a generated .env:

* ``docker compose config --services`` -- what ``up`` starts -- lists no nginx;
* ``docker compose restart nginx`` exits 0 having done nothing, so the script's
  "nginx reloaded" line is printed for a no-op.

On a bare server nothing else listens on port 80, so certbot fails and the
script dies at step 7. It cannot run here (root, apt, DNS, a real certificate),
so this file holds the contract instead: every compose call it makes enables
the profile, and the .env it generates persists it for the commands that come
after it -- ``deployments/deploy.sh`` on every CI deploy, and the operator's own.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = (ROOT / "deployments" / "vps_bootstrap.sh").read_text(encoding="utf-8")


def _nginx_profile() -> str:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    profiles = compose["services"]["nginx"].get("profiles") or []
    assert len(profiles) == 1, f"expected nginx in exactly one profile, found {profiles}"
    return profiles[0]


def test_the_script_relies_on_the_bundled_nginx():
    """If this stops being true the rest of the file is moot -- say so instead of passing."""
    assert "certbot certonly --webroot" in SCRIPT
    assert re.search(r"restart nginx", SCRIPT)


def test_every_compose_command_enables_the_nginx_profile():
    profile = _nginx_profile()
    definitions = re.findall(r"^\s*COMPOSE=\((.*)\)\s*$", SCRIPT, flags=re.M)
    assert definitions, "found no COMPOSE=(...) definition -- the parser is not reading the script"
    for definition in definitions:
        assert f"--profile {profile}" in definition, (
            f"COMPOSE=({definition}) does not enable the '{profile}' profile, so `up` never starts "
            "nginx and certbot's HTTP-01 challenge has nothing answering on port 80"
        )
    bare = [line.strip() for line in SCRIPT.splitlines() if re.match(r"^\s*(sudo\s+)?docker compose\b", line)]
    assert not bare, f"compose called outside the COMPOSE array (no profile): {bare}"


def test_the_generated_env_keeps_the_profile_for_later_deploys():
    profile = _nginx_profile()
    assert re.search(rf'env_set\s+COMPOSE_PROFILES\s+"?{re.escape(profile)}"?', SCRIPT), (
        "the generated .env does not set COMPOSE_PROFILES, so deployments/deploy.sh and every "
        "manual `docker compose` on this server run without nginx"
    )
