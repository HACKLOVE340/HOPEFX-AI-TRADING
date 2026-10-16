# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""The readiness probe must not report ready while the startup gate refuses traffic.

F-34 was recorded on 2026-10-12 as "15 s post-boot 503 · warm-up only · document
it". Re-measured on this instance on 2026-10-16 (`t+` from process start), the
window is not the whole problem — the DISAGREEMENT inside it is:

    t+6..11s   /api/health/ready 503 ready=false   /api/portfolio/summary 503
    t+13..27s  /api/health/ready 200 ready=true    /api/portfolio/summary 503
    t+29s      /api/health/ready 200 ready=true    /api/portfolio/summary 401

Sixteen seconds in which an uptime probe, a load balancer or a first-load browser
session was told the service was READY while `StartupGateMiddleware` refused every
gated route with 503. `/api/health` is deliberately in the gate's always-allow
list so a probe CAN answer during startup, which is exactly why the answer has to
be honest: the probe's verdict now rests on the same `app_state.initialized` flag
the gate reads, and `failed_critical` names `startup`.

These tests drive the real health router and the real gate in one app, with every
OTHER component stubbed healthy — so the only thing that can make readiness false
is startup state, and the second test is the one that fails against the pre-repair
code (it would answer 200 `ready:true` with the gate still closed).
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import health as health_module
from api.health import ComponentStatus, _startup_component, router as health_router
from core.app_state import app_state as real_app_state
from core.middleware import setup_startup_gate

_HEALTHY_CHECKS = (
    "_check_redis",
    "_check_token_revocation",
    "_check_database",
    "_check_kill_switch",
    "_check_ml_model",
    "_check_orchestrator",
    "_check_broker",
    "_check_db_migrations",
    "_check_price_engine",
    "_check_brain",
    "_check_master_control",
    "_check_db_pool",
)


def _healthy(name: str):
    async def _check() -> ComponentStatus:
        return ComponentStatus(name=name, status="healthy", critical=True, detail="stubbed healthy for this test")

    return _check


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch):
    """The real gate + the real health router, and nothing else unmeasured."""
    for attribute in _HEALTHY_CHECKS:
        monkeypatch.setattr(health_module, attribute, _healthy(attribute.removeprefix("_check_")))
    # The gate is ON for every test here even if an earlier test in this process
    # disabled it with os.environ.setdefault("STARTUP_GATE", "false").
    monkeypatch.setenv("STARTUP_GATE", "true")

    app = FastAPI()

    @app.get("/api/positions")
    async def positions():  # pragma: no cover - body is not reached while gated
        return {"positions": []}

    app.include_router(health_router)
    setup_startup_gate(app)
    # The wiring that makes agreement possible at all: the gate reads
    # `app.state.app_state`, the probe reads `core.app_state.app_state`, and in
    # the real app (`app.py`) those are the same object. A test app that wires
    # only one of them measures a disagreement it created itself.
    app.state.app_state = real_app_state
    return TestClient(app, raise_server_exceptions=False)


def _set_initialized(monkeypatch: pytest.MonkeyPatch, value: bool) -> None:
    monkeypatch.setattr(real_app_state, "initialized", value, raising=False)


def test_the_startup_flag_is_the_first_critical_component(client, monkeypatch):
    """A caller reading only the head of the list must still learn the truth."""
    _set_initialized(monkeypatch, False)
    body = client.get("/api/health/ready").json()
    assert body["components"][0]["name"] == "startup", body["components"][0]
    assert body["components"][0]["critical"] is True


def test_a_probe_cannot_be_green_while_the_gate_is_closed(client, monkeypatch):
    """The defect, as an assertion: gate 503 + probe 503, and the body says why."""
    _set_initialized(monkeypatch, False)

    gated = client.get("/api/positions")
    probe = client.get("/api/health/ready")

    assert gated.status_code == 503, "the gate is closed, so this route must be refused"
    assert probe.status_code == 503, "a probe was told the service was ready while the gate refused traffic"
    assert probe.json()["ready"] is False
    assert probe.json()["failed_critical"] == ["startup"], probe.json()["failed_critical"]


def test_the_same_probe_is_green_once_the_process_has_started(client, monkeypatch):
    _set_initialized(monkeypatch, True)

    gated = client.get("/api/positions")
    probe = client.get("/api/health/ready")

    assert probe.status_code == 200
    assert probe.json()["ready"] is True
    assert "startup" not in probe.json()["failed_critical"]
    assert gated.status_code != 503, "the gate must open on the same flag the probe reads"


def test_the_component_names_the_gate_rather_than_saying_degraded(client, monkeypatch):
    _set_initialized(monkeypatch, False)
    body = client.get("/api/health/ready").json()
    startup = next(c for c in body["components"] if c["name"] == "startup")
    assert "StartupGateMiddleware" in startup["detail"], startup["detail"]
    assert "Retry-After" in startup["detail"], startup["detail"]


def test_the_probe_answers_with_readiness_not_with_the_gates_generic_body(client, monkeypatch):
    """`/api/health` stays allowed through the gate so a probe can answer at all.

    If that exemption is ever removed, the probe gets the gate's generic
    `{"detail": "Server is starting up..."}` and no component list — which is
    how this defect would come back with the gate's own body hiding it.
    """
    _set_initialized(monkeypatch, False)
    body = client.get("/api/health/ready").json()
    assert "components" in body
    assert body.get("status") != "starting", body


def test_the_sync_readiness_proxy_is_not_a_rollback_condition_during_startup(monkeypatch):
    """`_check_ready_sync` feeds the auto-rollback trigger, not the probe.

    Startup is not a degradation to roll feature flags back over, so the two
    must NOT be collapsed into one another: the trigger's predicate answers on
    circuit breakers and lockdown only. Pinned here because the trigger's
    docstring used to claim it was the probe.
    """
    _set_initialized(monkeypatch, False)
    before = health_module._check_ready_sync()
    _set_initialized(monkeypatch, True)
    after = health_module._check_ready_sync()

    assert before == after, (
        "the rollback proxy followed startup state: rolling feature flags back during every boot "
        "is not what this trigger is for"
    )


def test_the_startup_component_is_directly_readable_and_says_the_same_thing(monkeypatch):
    _set_initialized(monkeypatch, False)
    component = _startup_component()
    assert (component.name, component.status, component.critical) == ("startup", "degraded", True)
    _set_initialized(monkeypatch, True)
    healthy = _startup_component()
    assert (healthy.name, healthy.status, healthy.critical) == ("startup", "healthy", True)
