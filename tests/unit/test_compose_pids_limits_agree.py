"""Compose v5 refuses a service whose two pids limits disagree.

Hosted CI, 2026-12-06 (Docker Compose v5.7.1): `docker compose config` on the
main compose file exited 1 with

    services.celery-beat: can't set distinct values on 'pids_limit' and
    'deploy.resources.limits.pids': invalid compose project

Four services set `pids_limit: 256` and a `deploy.resources.limits` block with
no `pids`. Compose v5 reads the missing value as 0 and calls the pair distinct,
so the stack could not be validated, started, logged or torn down. Both keys now
carry the same number: older Compose enforces `pids_limit`, newer Compose
accepts the pair.

The first test reads the files and needs no Docker, so it cannot stand down on a
machine without it. The second asks Compose itself where Compose exists.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILES = sorted(
    p for p in [*ROOT.glob("docker-compose*.yml"), *(ROOT / "deployments").glob("docker-compose*.yml")] if p.is_file()
)

GATE_C = ROOT / "scripts" / "ci" / "gate_c_docker_compose.py"

_SMOKE_ENV = {
    "POSTGRES_USER": "hopefx",
    "POSTGRES_PASSWORD": "ci-smoke-password",  # pragma: allowlist secret
    "POSTGRES_DB": "hopefx",
    "REDIS_PASSWORD": "ci-smoke-redis",  # pragma: allowlist secret
    "CONFIG_ENCRYPTION_KEY": "a" * 64,
    "CONFIG_SALT": "b" * 32,
    "SECURITY_JWT_SECRET": "ci-smoke-jwt-secret-minimum-32-chars!!",  # pragma: allowlist secret
    "ANTHROPIC_API_KEY": "ci-placeholder",  # pragma: allowlist secret
    "OPENAI_API_KEY": "ci-placeholder",  # pragma: allowlist secret
    "APP_ENV": "production",
    "PAPER_TRADING": "true",
    "HOPEFX_DOMAIN": "localhost",
    "APP_BASE_URL": "http://localhost",
    "ALLOWED_ORIGINS": "http://localhost",
    "GRAFANA_ADMIN_PASSWORD": "ci-smoke-grafana",  # pragma: allowlist secret
    "ALERTMANAGER_SMTP_FROM": "ci@localhost",
    "ALERTMANAGER_SMTP_TO": "ci@localhost",
    "ALERTMANAGER_SMTP_HOST": "localhost:587",
    "ALERTMANAGER_SMTP_USERNAME": "ci",
    "ALERTMANAGER_SMTP_PASSWORD": "ci-password",  # pragma: allowlist secret
}


def _pids_pairs(path: Path) -> list[tuple[str, object, object]]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    pairs = []
    for name, svc in (doc.get("services") or {}).items():
        if not isinstance(svc, dict) or "pids_limit" not in svc:
            continue
        limits = ((svc.get("deploy") or {}).get("resources") or {}).get("limits")
        if limits is None:
            continue  # no deploy limits block: nothing for Compose to compare
        pairs.append((name, svc["pids_limit"], limits.get("pids")))
    return pairs


def test_the_main_compose_file_still_limits_pids():
    """The fix must not be 'delete the limit': the four app services keep 256."""
    pairs = {name: top for name, top, _ in _pids_pairs(ROOT / "docker-compose.yml")}
    assert pairs == {"app": 256, "trading": 256, "celery-worker": 256, "celery-beat": 256}


def test_the_repositorys_own_compose_gate_still_passes_on_the_main_file():
    """Editing the limits must not disturb the structural safety defaults gate C holds.

    `scripts/ci/gate_c_docker_compose.py` is the repository's own check of the main compose file
    (paper trading defaults to true, the TLS defaults, the alertmanager build). The pids fix touched
    four services in that file; running the gate proves it did not move any of those.
    """
    result = subprocess.run([sys.executable, str(GATE_C)], capture_output=True, text=True, check=False, timeout=60)
    assert result.returncode == 0, (result.stdout + result.stderr)[-800:]


@pytest.mark.parametrize("path", COMPOSE_FILES, ids=lambda p: p.name)
def test_pids_limit_and_deploy_pids_carry_the_same_value(path: Path):
    disagree = [(n, top, dep) for n, top, dep in _pids_pairs(path) if top != dep]
    assert disagree == [], (
        f"{path.name}: pids_limit and deploy.resources.limits.pids differ for {disagree}; "
        "Compose v5 rejects the whole project"
    )


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker CLI not installed")
def test_compose_itself_accepts_the_main_file(tmp_path: Path):
    probe = subprocess.run(["docker", "compose", "version"], capture_output=True, text=True, check=False)
    if probe.returncode != 0:
        pytest.skip("docker compose plugin not available")
    # The services name `env_file: .env`, resolved against the project directory, so the
    # project directory is a scratch one holding only that file. Without this the test
    # passed only on a machine that already had a `.env` in the repository root.
    (tmp_path / ".env").write_text("".join(f"{k}={v}\n" for k, v in _SMOKE_ENV.items()), encoding="utf-8")
    result = subprocess.run(
        [
            "docker",
            "compose",
            "--project-directory",
            str(tmp_path),
            "-f",
            str(ROOT / "docker-compose.yml"),
            "config",
            "--quiet",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr[-800:]
