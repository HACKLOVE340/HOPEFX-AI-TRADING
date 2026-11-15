# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Readiness said "ready" for a process that could not authenticate anybody.

`auth/service.py::_TokenBlacklist.is_revoked` fails closed when it cannot reach
Redis, and `api/auth.py` converts `TokenRevocationUnavailable` into a 503 for
every request carrying a JWT. There is no development exemption: the check is
the same in every environment, because a token revoked by another worker cannot
be distinguished from an unreachable store.

Measured on a dev server with Redis stopped and no other change:

    POST /api/auth/login         200   (credentials verified, tokens issued)
    GET  /api/auth/me            503   {"detail": "Authentication service temporarily unavailable"}
    GET  /api/trading/balance    503   (same)
    GET  /health/ready           200   {"ready": true}
    GET  /api/health/ready       503   only because the ML model is stale (A0)

So the two readiness surfaces disagreed with each other and both disagreed with
reality. The causes were three:

  * `api/health.py::_check_redis` set `critical` from `APP_ENV`, so outside
    production a dead Redis was a warning — while `_check_ready_sync` in the
    same file already refused when the redis breaker was open.
  * `core/health.py::readiness_probe` (the probe `k8s/k8s-deployment.yaml`
    targets, per `test_readiness_probes_target_ready.py`) swallowed the Redis
    error outright — "don't block traffic" — although the same call reads the
    lockdown flag, so an unreadable kill switch was also waved through.
  * The documentation said Redis was optional (`docs/LOCAL_DEVELOPMENT.md`
    "degrades gracefully without Redis", `docs/QUICKSTART.md` "Redis is
    optional for dev"), which is true of the EventBus and false of auth.

Nothing here weakens the fail-closed path; it makes the probe agree with it.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.unit


# ── api/health.py — the component check ──────────────────────────────────────


@pytest.mark.asyncio
async def test_redis_is_critical_in_development_too(monkeypatch) -> None:
    """The `_is_prod` conditional was the defect, so vary APP_ENV and expect one answer."""
    import redis.asyncio as aioredis

    from api import health

    def _refuse(*_args, **_kwargs):
        raise ConnectionError("Error 111 connecting to localhost:6379. Connection refused.")

    monkeypatch.setenv("APP_ENV", "development")
    # The scenario under test is a CONFIGURED Redis that is stopped. Without
    # this pin a bare environment (no REDIS_URL) answers the unset-URL branch
    # — a different component state, pinned by F-33's own tests.
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr(aioredis, "from_url", _refuse)

    component = await health._check_redis()

    assert component.name == "redis"
    assert component.status == "down"
    assert component.critical is True, (
        "a dead Redis refuses every authenticated request; readiness must not call it non-critical"
    )


@pytest.mark.asyncio
async def test_readiness_is_not_ready_when_redis_cannot_be_reached(monkeypatch) -> None:
    """End to end through the route handler, not just the component."""
    import redis.asyncio as aioredis

    from api import health

    def _refuse(*_args, **_kwargs):
        raise ConnectionError("connection refused")

    monkeypatch.setattr(aioredis, "from_url", _refuse)
    monkeypatch.setattr(health, "_run_all_checks", _redis_down_components)

    response = await health.readiness()

    assert response.status_code == 503
    assert b"redis" in response.body


async def _redis_down_components() -> list:
    from api.health import ComponentStatus

    return [
        ComponentStatus(name="database", status="healthy", critical=True, latency_ms=1.0, detail="SELECT 1 OK"),
        ComponentStatus(
            name="redis",
            status="down",
            critical=True,
            latency_ms=1.0,
            detail="Error 111 connecting to localhost:6379",
        ),
    ]


def test_the_two_readiness_paths_agree_on_redis(monkeypatch) -> None:
    """`_check_ready_sync` already refused an open redis breaker.

    Two functions answering one question is how they drifted apart; this pins
    that the sync path still refuses, so both sides move together.
    """
    import resilience.service_circuit_breakers as breakers

    from api import health

    monkeypatch.setattr(breakers, "redis_breaker", SimpleNamespace(is_open=True))
    assert health._check_ready_sync() is False


# ── core/health.py — the probe Kubernetes targets ────────────────────────────


def _registered_readiness(app_state: SimpleNamespace):
    """Register the health routes on a bare app and return the /ready endpoint."""
    from fastapi import FastAPI

    from core.health import register_health_routes

    app = FastAPI()

    class _KillSwitch:
        @staticmethod
        def is_active() -> bool:
            return False

    register_health_routes(app, app_state, _KillSwitch())
    return next(route.endpoint for route in app.routes if getattr(route, "path", "") == "/ready")


def _ready_app_state() -> SimpleNamespace:
    """Everything /ready checks, in the state that made it answer 200."""
    return SimpleNamespace(
        initialized=True,
        db_engine=None,  # skips the SQL probe; schema state is what matters
        schema_state=SimpleNamespace(verified=True),
        config=None,
        cache=None,
        auth_service=object(),
    )


@pytest.mark.asyncio
async def test_kubernetes_readiness_refuses_when_redis_is_unreachable(monkeypatch) -> None:
    import redis as redis_sync

    def _refuse(*_args, **_kwargs):
        raise ConnectionError("Error 111 connecting to localhost:6379. Connection refused.")

    # Configured-but-stopped is the scenario: an unset URL is the other
    # branch and would answer ready without ever dialling.
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr(redis_sync, "from_url", _refuse)

    response = await _registered_readiness(_ready_app_state())()

    assert getattr(response, "status_code", 200) == 503, (
        f"readiness answered {response!r}: this probe decides whether a pod takes traffic, and "
        "without Redis the process can neither authenticate a caller nor read the lockdown flag"
    )
    assert b"redis_unavailable" in response.body


@pytest.mark.asyncio
async def test_kubernetes_readiness_passes_when_redis_answers(monkeypatch) -> None:
    """The positive control: the refusal above must be about Redis, not about a broken fixture."""
    import redis as redis_sync

    class _Client:
        def get(self, _key):
            return None

        def close(self):
            return None

    monkeypatch.setattr(redis_sync, "from_url", lambda *_a, **_k: _Client())

    response = await _registered_readiness(_ready_app_state())()

    assert response == {"ready": True}


@pytest.mark.asyncio
async def test_kubernetes_readiness_still_refuses_during_a_lockdown(monkeypatch) -> None:
    """The flag read in the same block, pinned so the Redis fix cannot quietly drop it."""
    import redis as redis_sync

    class _Client:
        def get(self, _key):
            return b"true"

        def close(self):
            return None

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")  # configured store: the lockdown branch dials it
    monkeypatch.setattr(redis_sync, "from_url", lambda *_a, **_k: _Client())

    response = await _registered_readiness(_ready_app_state())()

    assert response.status_code == 503
    assert b"lockdown_active" in response.body
