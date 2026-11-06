# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The private job runner remains unwired: no deployment was authorized.

This is deliberately only a disabled-state regression guard, not a guessed
deployment contract. The owner-approved detached-signature waiver and exact
commit/digest allowlist pin permit synthetic-only code integration, not a
service, endpoint, secret, image, or network attachment.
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
RUNNER_SETTINGS = (RUNNER_URL, "AI_JOB_RUNNER_SECRET", "AI_JOB_RUNNER_EXPECTED_COMMIT")
HOSTINGER_COMPOSE = ROOT / "deployments" / "docker-compose.hostinger.yml"
APP_SOURCE_DIRS = ("api", "ai", "core", "execution", "risk", "ml")
# The one reviewed bridge that reads the endpoint (see the integration doc).
ALLOWED_RUNNER_READERS = {"ai/job_runner_client.py"}


def _compose(path: Path = CANONICAL_COMPOSE) -> dict:
    parsed = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(parsed, dict)
    return parsed


@pytest.mark.parametrize("compose_path", (CANONICAL_COMPOSE, HOSTINGER_COMPOSE))
def test_canonical_compose_does_not_declare_or_attach_an_external_runner(compose_path):
    """Keep the canonical deployment free of a guessed runner service/network."""
    compose = _compose(compose_path)
    services = compose.get("services") or {}
    runner_services = [name for name in services if re.search(r"(^|[-_])runner($|[-_])", name, flags=re.IGNORECASE)]
    assert not runner_services, (
        f"external runner services {runner_services!r} are prohibited until source and contract review"
    )

    rendered = yaml.safe_dump(compose, sort_keys=True).lower()
    assert "hopefx-ai-job-runner" not in rendered, "do not invent or pin an unavailable runner image"
    assert "hopefx-ai-runner-internal" not in rendered, (
        "do not create/attach the runner network until the intended app/runner contract is reviewed"
    )


@pytest.mark.parametrize("setting", RUNNER_SETTINGS)
def test_runner_endpoint_has_no_default_or_compose_injection(setting):
    """Every runner setting is declared, but never populated by default.

    Per docs/audit/AI_CORE_JOB_RUNNER_INTEGRATION_2026-10-10.md the variable is
    declared with an empty default so the bridge returns 503 until a real runner
    is deployed. A non-empty default, or Compose injecting a literal endpoint,
    would be wiring the unreviewed runner by accident.
    """
    env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
    match = re.search(rf"^{setting}=(.*)$", env_example, flags=re.MULTILINE)
    assert match, f"{setting} should be declared in .env.example (blank)"
    assert match.group(1) == "", f"{setting} must default to empty in .env.example"

    for compose_path in (CANONICAL_COMPOSE, HOSTINGER_COMPOSE):
        parsed = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
        services = (parsed or {}).get("services") or {}
        assert services["app"]["environment"][setting] == "${" + setting + ":-}"
        for service_name, service in services.items():
            env = (service or {}).get("environment") or {}
            if isinstance(env, list):
                env = dict(item.split("=", 1) if "=" in item else (item, "") for item in env)
            if setting in env:
                assert env[setting] == "${" + setting + ":-}", (
                    f"{compose_path.name}:{service_name} must pass {setting} through with an empty default, "
                    f"not {env[setting]!r}"
                )


def test_application_code_does_not_consume_a_runner_endpoint():
    """Only the designated bridge may read the runner URL; no other code may."""
    references = []
    for source_dir in APP_SOURCE_DIRS:
        for path in (ROOT / source_dir).rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if any(setting in line for setting in RUNNER_SETTINGS):
                    references.append(f"{path.relative_to(ROOT).as_posix()}:{line_number}")
    unexpected = [ref for ref in references if ref.split(":", 1)[0] not in ALLOWED_RUNNER_READERS]
    assert not unexpected, f"runner endpoint read outside the reviewed bridge: {unexpected}"


def test_the_bridge_refuses_to_run_when_the_endpoint_is_unset(monkeypatch):
    """Unset means unconfigured: the client refuses rather than calling anything."""
    from ai.job_runner_client import RunnerClient

    for setting in RUNNER_SETTINGS:
        monkeypatch.delenv(setting, raising=False)
    client = RunnerClient()
    assert client.base_url == ""
    assert client.secret == ""
    assert client.expected_commit is None
    assert client.configured is False
    with pytest.raises(RuntimeError, match="not configured"):
        client._headers()
