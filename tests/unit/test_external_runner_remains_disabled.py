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
APP_SOURCE_DIRS = ("api", "ai", "core", "execution", "risk", "ml")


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
    """No runtime endpoint is configured while the external runner is unreviewed."""
    env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert not re.search(rf"^{RUNNER_URL}=", env_example, flags=re.MULTILINE), (
        f"{RUNNER_URL} must not have a generated/default endpoint"
    )

    services = (_compose().get("services") or {})
    explicit_injections = [
        service_name
        for service_name, service in services.items()
        if RUNNER_URL in (service.get("environment") or {})
    ]
    assert not explicit_injections, f"{RUNNER_URL} must not be injected into services: {explicit_injections}"


def test_application_code_does_not_consume_a_runner_endpoint():
    """Prevent an implicit client from turning a manually set env var into wiring."""
    references = []
    for source_dir in APP_SOURCE_DIRS:
        for path in (ROOT / source_dir).rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if RUNNER_URL in line:
                    references.append(f"{path.relative_to(ROOT)}:{line_number}")
    assert not references, (
        f"runner endpoint consumption is blocked pending source/contract review: {references}"
    )
