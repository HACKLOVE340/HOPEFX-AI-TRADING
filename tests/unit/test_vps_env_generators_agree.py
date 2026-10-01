# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The VPS .env generators must produce what the app needs, and the same thing.

Three scripts write a production .env, and until 2026-10-01 nothing ran the one
on the CI deploy path:

* ``deployments/gen_env.sh``    -- what ``deployments/vps_bootstrap.sh`` does
  inline, and what an operator on an already-provisioned VPS runs.
* ``deployments/vps_bootstrap.sh`` -- bare server to running stack. Needs root,
  apt, DNS and certbot, so it cannot run here; its key set is held equal to
  gen_env.sh's instead, because the two are a copy of one another.
* ``scripts/bootstrap_env.py``  -- already covered by
  ``test_bootstrap_env_generates_a_deployable_env.py``.

Measured: gen_env.sh's output passes production startup validation but carries
no ``DB_ENCRYPTION_KEY``, while bootstrap_env.py and bootstrap_dev.py both
generate one. That key is fail-open -- absent, ``database/encryption.py`` stores
``EncryptedString`` columns without the AES-GCM layer and says nothing. (TOTP
seeds are still Fernet-encrypted by ``auth/service.py`` with
``CONFIG_ENCRYPTION_KEY``; what was missing is the column layer, not all
encryption.) Which script an operator happened to follow decided whether that
layer existed.

Fresh deployments only: both scripts refuse to touch an existing .env, and the
key must NOT be added by hand to a deployment with enrolled 2FA users -- their
stored seeds predate it and would read back as None (a lockout).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess  # nosec B404 -- runs bash/python with fixed arguments
import sys
from pathlib import Path

import pytest
from dotenv import dotenv_values

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
GEN_ENV = ROOT / "deployments" / "gen_env.sh"
VPS_BOOTSTRAP = ROOT / "deployments" / "vps_bootstrap.sh"

_TOOLS = ("bash", "openssl", "awk", "shuf", "fold", "tr")
_MISSING = [t for t in _TOOLS if shutil.which(t) is None]


@pytest.fixture(scope="module")
def gen_env_output(tmp_path_factory) -> dict[str, str]:
    if _MISSING:
        pytest.skip(f"gen_env.sh needs {', '.join(_MISSING)}")
    repo = tmp_path_factory.mktemp("vps")
    (repo / "deployments").mkdir()
    shutil.copy2(GEN_ENV, repo / "deployments" / "gen_env.sh")
    shutil.copy2(ROOT / ".env.production.example", repo / ".env.production.example")
    # No docker-compose.yml in the copy: gen_env.sh's compose check is advisory
    # and would otherwise depend on whether this machine has a Docker daemon.
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "LC_ALL")}
    proc = subprocess.run(  # nosec B603 -- fixed argv
        ["bash", str(repo / "deployments" / "gen_env.sh"), "example.com"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, f"gen_env.sh failed:\n{proc.stdout[-1500:]}\n{proc.stderr[-1500:]}"
    values = dotenv_values(repo / ".env")
    return {k: v for k, v in values.items() if v is not None}


def test_gen_env_output_passes_production_startup_validation(gen_env_output):
    """Validated as the compose app container sees it: compose overrides the two DSNs."""
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME")}
    env.update(gen_env_output)
    env["DATABASE_URL"] = f"postgresql://hopefx:{gen_env_output['POSTGRES_PASSWORD']}@postgres:5432/hopefx"
    env["REDIS_URL"] = f"redis://:{gen_env_output['REDIS_PASSWORD']}@redis:6379/0"
    probe = (
        "import sys; sys.path.insert(0, sys.argv[1])\n"
        "from config.startup_validator import validate_environment, StartupValidationError\n"
        "try:\n    validate_environment(strict=False); print('PASS')\n"
        "except StartupValidationError as e:\n    print(e)\n"
    )
    proc = subprocess.run(  # nosec B603 -- fixed argv
        [sys.executable, "-c", probe, str(ROOT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert proc.stdout.strip().endswith("PASS"), proc.stdout[-2000:] + proc.stderr[-2000:]


def test_gen_env_generates_a_usable_column_encryption_key(gen_env_output, monkeypatch):
    raw = gen_env_output.get("DB_ENCRYPTION_KEY", "")
    assert raw, "gen_env.sh wrote no DB_ENCRYPTION_KEY -- EncryptedString columns lose their AES-GCM layer"

    from database import encryption

    monkeypatch.setenv("DB_ENCRYPTION_KEY", raw)
    key = encryption._load_key()
    assert key is not None and len(key) == 32, "the loader rejected the generated key, which disables encryption"


def _keys_set_by(script: Path) -> set[str]:
    text = script.read_text(encoding="utf-8")
    direct = set(re.findall(r'^\s*env_set\s+"?([A-Z][A-Z0-9_]+)', text, flags=re.M))
    looped: set[str] = set()
    for body in re.findall(r"^\s*for v in (.*?);\s*do\s*\n\s*env_set \"\$v\"", text, flags=re.M | re.S):
        looped |= set(re.findall(r"[A-Z][A-Z0-9_]+", body))
    return direct | looped


#: Keys that differ between the two on purpose. Each needs a reason; anything
#: else that differs is drift between two copies of one generator.
_DELIBERATE = {
    # vps_bootstrap.sh terminates TLS with the bundled nginx and must keep its
    # profile enabled; gen_env.sh is for servers whose proxy may be Traefik or
    # Caddy, where starting nginx would fight for ports 80/443.
    "COMPOSE_PROFILES": "vps_bootstrap.sh",
}


def test_vps_bootstrap_generates_every_key_gen_env_generates():
    gen, vps = _keys_set_by(GEN_ENV), _keys_set_by(VPS_BOOTSTRAP)
    assert len(gen) > 20, f"the parser found only {sorted(gen)} -- it is not reading gen_env.sh"
    only_vps = {k for k in vps - gen if _DELIBERATE.get(k) != "vps_bootstrap.sh"}
    only_gen = {k for k in gen - vps if _DELIBERATE.get(k) != "gen_env.sh"}
    assert only_gen == set(), f"vps_bootstrap.sh does not generate: {sorted(only_gen)}"
    assert only_vps == set(), f"gen_env.sh does not generate: {sorted(only_vps)}"
    for key, owner in _DELIBERATE.items():
        assert key in (vps if owner == "vps_bootstrap.sh" else gen), (
            f"{key} is excused for {owner} but it no longer sets it"
        )


def test_no_generated_value_needs_shell_quoting(gen_env_output):
    """No value may carry a character the shell readers of this file would misread."""
    bad = {k: v for k, v in gen_env_output.items() if re.search(r"[\s#$`\"'\\]", v)}
    assert not bad, json.dumps(sorted(bad))


def test_the_documented_seed_step_accepts_gen_env_output(gen_env_output, tmp_path):
    """DEPLOYMENT.md's next step after generating is `scripts/bootstrap_prod.py`.

    Measured 2026-10-01 on a live stack: with gen_env.sh's output it exited 1 with
    "BOOTSTRAP_SUPERADMIN_EMAIL is not set", because .env.production.example (its
    template) lacked the key that .env.example (bootstrap_env.py's template) has.
    """
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME")}
    env.update(gen_env_output)
    env["DATABASE_URL"] = f"sqlite:///{tmp_path / 'seed.db'}"
    env["APP_ENV"] = "development"  # sqlite is refused in production; the seed logic is identical
    # In a deployment preflight.sh has already migrated; create the schema the
    # way scripts/bootstrap_dev.py does so this test exercises only the seed step.
    schema = (
        "import os, sys; sys.path.insert(0, sys.argv[1])\n"
        "from sqlalchemy import create_engine\n"
        "from database.models import Base\n"
        "import database.user_models  # noqa: F401 -- registers the users table\n"
        "Base.metadata.create_all(create_engine(os.environ['DATABASE_URL']))\n"
    )
    made = subprocess.run(  # nosec B603 -- fixed argv
        [sys.executable, "-c", schema, str(ROOT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert made.returncode == 0, made.stderr[-1500:]
    proc = subprocess.run(  # nosec B603 -- fixed argv
        [sys.executable, str(ROOT / "scripts" / "bootstrap_prod.py")],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-1500:]
