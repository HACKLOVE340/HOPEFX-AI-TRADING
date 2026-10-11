# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The unavailable private job runner must remain unwired until its source is reviewed.

This is deliberately only a disabled-state regression guard, not a guessed
runner API or Compose contract. The private runner source, image, port, auth,
mounts, capabilities, and network behavior are unavailable; do not add a
service, endpoint, secret, or network attachment based on assumptions.
"""

from __future__ import annotations

from pathlib import Path
import re

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
CANONICAL_COMPOSE = ROOT / "docker-compose.yml"
RUNNER_URL = "AI_JOB_RUNNER_URL"
HOSTINGER_COMPOSE = ROOT / "deployments" / "docker-compose.hostinger.yml"
APP_SOURCE_DIRS = ("api", "ai", "core", "execution", "risk", "ml")
# The one reviewed bridge that reads the endpoint (see the integration doc).
ALLOWED_RUNNER_READERS = {"ai/job_runner_client.py"}


def _compose() -> dict:
    parsed = yaml.safe_load(CANONICAL_COMPOSE.read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)
    return parsed


def test_canonical_compose_does_not_declare_or_attach_an_external_runner():
    """Keep the canonical deployment free of a guessed runner service/network."""
    compose = _compose()
    services = compose.get("services") or {}
    runner_services = [
        name for name in services
        if re.search(r"(^|[-_])runner($|[-_])", name, flags=re.IGNORECASE)
    ]
    assert not runner_services, (
        f"external runner services {runner_services!r} are prohibited until source and contract review"
    )

    rendered = yaml.safe_dump(compose, sort_keys=True).lower()
    assert "hopefx-ai-job-runner" not in rendered, "do not invent or pin an unavailable runner image"
    assert "hopefx-ai-runner-internal" not in rendered, (
        "do not create/attach the runner network until the intended app/runner contract is reviewed"
    )


def test_runner_endpoint_has_no_default_or_compose_injection():
    """The runner URL is declared, but never set to a value by default.

    Per docs/audit/AI_CORE_JOB_RUNNER_INTEGRATION_2026-10-10.md the variable is
    declared with an empty default so the bridge returns 503 until a real runner
    is deployed. A non-empty default, or Compose injecting a literal endpoint,
    would be wiring the unreviewed runner by accident.
    """
    env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
    match = re.search(rf"^{RUNNER_URL}=(.*)$", env_example, flags=re.MULTILINE)
    assert match, f"{RUNNER_URL} should be declared in .env.example (blank)"
    assert match.group(1).strip() == "", f"{RUNNER_URL} must default to empty in .env.example"

    for compose_path in (CANONICAL_COMPOSE, HOSTINGER_COMPOSE):
        parsed = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
        services = (parsed or {}).get("services") or {}
        for service_name, service in services.items():
            env = (service or {}).get("environment") or {}
            if isinstance(env, list):
                env = dict(item.split("=", 1) if "=" in item else (item, "") for item in env)
            if RUNNER_URL in env:
                assert env[RUNNER_URL] == "${AI_JOB_RUNNER_URL:-}", (
                    f"{compose_path.name}:{service_name} must pass {RUNNER_URL} through with an empty default, "
                    f"not {env[RUNNER_URL]!r}"
                )


def test_application_code_does_not_consume_a_runner_endpoint():
    """Only the designated bridge may read the runner URL; no other code may."""
    references = []
    for source_dir in APP_SOURCE_DIRS:
        for path in (ROOT / source_dir).rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if RUNNER_URL in line:
                    references.append(f"{path.relative_to(ROOT).as_posix()}:{line_number}")
    unexpected = [ref for ref in references if ref.split(":", 1)[0] not in ALLOWED_RUNNER_READERS]
    assert not unexpected, f"runner endpoint read outside the reviewed bridge: {unexpected}"


def test_the_bridge_refuses_to_run_when_the_endpoint_is_unset(monkeypatch):
    """Unset means unconfigured: the client refuses rather than calling anything."""
    from ai.job_runner_client import RunnerClient

    monkeypatch.delenv(RUNNER_URL, raising=False)
    monkeypatch.delenv("AI_JOB_RUNNER_SECRET", raising=False)
    client = RunnerClient()
    assert client.base_url == ""
    with pytest.raises(RuntimeError, match="not configured"):
        client._headers()
