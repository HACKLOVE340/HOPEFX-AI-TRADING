# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The private job runner is unwired by default, and functional only when configured.

The disabled half is a regression guard, not a guessed runner API or Compose
contract. The private runner source, image, port, auth, mounts, capabilities and
network behavior are unavailable; do not add a service, endpoint, secret or
network attachment based on assumptions.

The acceptance half exists because *the gate was passing while the feature was
broken*. Every route in `api/ai_core_jobs.py` built its own `RunnerClient()` with
no arguments, so all four took the constructor's deliberate no-endpoint default
and the surface answered 503 by construction — the same 503 an unset environment
produces, so the guard could not tell "correctly unwired" from "wired and
nothing can ever work". G01 in the 135-product expansion plan. A gate that only
pins the refusal is half a gate: these tests prove that a configured endpoint
and secret actually reach the runner (transport captured, path, header and
signature asserted) and that the unset refusal *names the setting* an operator
must set, so nobody has to grep the codebase to find the knob.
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
    runner_services = [name for name in services if re.search(r"(^|[-_])runner($|[-_])", name, flags=re.IGNORECASE)]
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


# ── acceptance: a configured runner is actually reached ────────────────────────

RUNNER_SECRET = "AI_JOB_RUNNER_SECRET"


def _jobs_client():
    """The real router, admin-authenticated, no runner fakes beyond the transport."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api.ai_core_jobs import router
    from api.auth import TokenPayload, get_current_user

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op-admin", role="admin")
    return TestClient(app)


def test_a_configured_runner_receives_the_signed_dispatch(monkeypatch):
    """End-to-end through the real client: env -> router -> transport.

    This is the test whose absence let the defect live. It fakes the *transport*
    (the network boundary) rather than the client, so everything between the
    environment variable and the socket is the shipping code: the resolver, the
    scheme check, the secret, `_headers`, the canonical JSON and the HMAC.
    """
    import hashlib
    import hmac
    import json as jsonlib

    import ai.job_runner_client as client_mod

    monkeypatch.setenv(RUNNER_URL, "https://runner.internal:8443")
    monkeypatch.setenv(RUNNER_SECRET, "s3cret-shared")
    seen: dict = {}

    class _Response:
        status_code = 202

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"job_id": "job-live-1", "status": "queued"}

    class _Transport:
        def __init__(self, **_kwargs: object) -> None:
            pass

        async def __aenter__(self) -> _Transport:
            return self

        async def __aexit__(self, *_exc: object) -> bool:
            return False

        async def post(self, url: str, *, headers=None, json=None):
            seen.update(url=url, headers=headers, body=json)
            return _Response()

    monkeypatch.setattr("ai.job_runner_client.httpx.AsyncClient", _Transport)

    response = _jobs_client().post(
        "/api/ai-core/jobs",
        json={"job_type": "backtest", "approval_ref": "APR-1", "requested_by": "op-admin"},
    )

    assert response.status_code == 202, response.text
    assert seen["url"] == "https://runner.internal:8443/v1/jobs", "the reviewed endpoint was not used"
    assert seen["headers"] == {"X-Runner-Secret": "s3cret-shared"}
    # The signature is not decoration: a runner that recomputes it must get the
    # same value, and the payload must carry the verified kit identity.
    body = dict(seen["body"])
    signature = body.pop("signature")
    canonical = jsonlib.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    assert signature == hmac.new(b"s3cret-shared", canonical, hashlib.sha256).hexdigest()
    # The wire carries the manifest's verified *parameters*, not a caller's field
    # defaults, so the kit the control plane approved is the kit described here.
    approved = client_mod.verify_and_pin(
        client_mod.RunnerJobRequest(job_type="backtest", approval_ref="APR-1", requested_by="op-admin")
    )[1].kit_manifest
    assert body["parameters"] == approved["parameters"], "the payload described a different job than the kit"
    # ...and the verified identity rides back on the acceptance.
    assert response.json()["kit_verification"]["allowed"] is True


def test_the_unset_endpoint_is_a_503_that_names_the_setting(monkeypatch):
    """The refusal an operator reads must contain the knob, not a riddle."""
    monkeypatch.delenv(RUNNER_URL, raising=False)
    monkeypatch.delenv(RUNNER_SECRET, raising=False)

    listing = _jobs_client().get("/api/ai-core/jobs/catalog")
    assert listing.status_code == 503
    detail = listing.json()["detail"]
    assert RUNNER_URL in detail, f"the refusal must name {RUNNER_URL}, got: {detail!r}"
    assert "Nothing was dispatched" in detail

    # And the secret half names the *other* setting, so the two are distinguishable.
    monkeypatch.setenv(RUNNER_URL, "https://runner.internal:8443")
    secretless = _jobs_client().get("/api/ai-core/jobs/catalog")
    assert secretless.status_code == 503
    assert RUNNER_SECRET in secretless.json()["detail"]
