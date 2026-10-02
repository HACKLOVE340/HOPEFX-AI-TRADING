# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_risk_thresholds_reach_the_ai_unprompted.py
===========================================================
Tier 3.2 (owner-approved roadmap, 2026-10-02): the AI only ever answered. Now,
when the account's drawdown crosses a real risk threshold, the assistant says
so unprompted — queued for the next visit to an AI surface, and pushed live on
the private ``alerts`` WebSocket channel the UI already subscribes to.

ONE trigger, the risk manager's own:

* **amber** — 60% of ``max_drawdown_pct`` (``RiskManager._DD_AMBER_FRAC``).
  This warning lived in ``_check_circuit_breakers``, which NOTHING in
  production calls: the engine updates equity through ``update_equity``, which
  halts at 100% and never evaluated amber. So the early warning had never fired
  outside a test. It now runs on that path, and re-arms once drawdown recovers
  below ``_DD_MED_FRAC`` (50%), so a second excursion warns again.
* **halt** — any trading halt.

The path is the existing one: the risk manager calls its listeners (which can
never raise into risk code) → the agent bus → a ``TriggerRegistry`` that only
ENQUEUES (``ai/bus/risk_threshold.py``, the ``health_failure`` pattern) →
drained outside the bus callback into the proactive feed
(``ai/assistant/proactive.py``) → ``GET /api/chat/notices``.

Nothing here changes a gate: the halt is exactly where it was, and a listener
that raises still leaves the account halted.
"""

from __future__ import annotations

import time

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

_SECRET = "test-only-jwt-secret-key-minimum-32-chars!!"  # pragma: allowlist secret


@pytest.fixture
def rm(tmp_path):
    from risk.manager import RiskConfig, RiskManager

    manager = RiskManager(
        # Daily-loss limit set high so these tests isolate the DRAWDOWN thresholds;
        # at the 5% default, a 5% one-day drop halts first (correctly).
        config=RiskConfig(max_drawdown_pct=0.10, max_daily_loss_pct=0.50),
        initial_balance=10_000.0,
        halt_state_file=tmp_path / "halt.json",
    )
    yield manager


@pytest.fixture
def events():
    from risk import manager as risk_manager

    seen: list[dict] = []
    risk_manager.add_threshold_listener(seen.append)
    yield seen
    risk_manager.remove_threshold_listener(seen.append)


@pytest.fixture(autouse=True)
def _clean_feed():
    from ai.assistant import proactive

    proactive.reset_for_testing()
    yield
    proactive.reset_for_testing()


# ── the risk manager's own thresholds, on the production path ────────────────


def test_amber_fires_once_from_update_equity(rm, events):
    rm.update_equity(9_500.0)  # 5% drawdown: below amber (6% of a 10% limit)
    assert events == []
    rm.update_equity(9_350.0)  # 6.5%: past amber
    rm.update_equity(9_300.0)  # 7%: still amber — not a second warning
    assert [e["level"] for e in events] == ["amber"]
    event = events[0]
    assert event["drawdown_pct"] == pytest.approx(6.5)
    assert event["limit_pct"] == pytest.approx(10.0)
    assert event["threshold_pct"] == pytest.approx(6.0)
    assert not rm._halt, "amber is a warning, never a halt"


def test_amber_rearms_after_recovery(rm, events):
    rm.update_equity(9_350.0)  # amber
    rm.update_equity(9_600.0)  # 4%: below 50% of the limit — re-armed
    rm.update_equity(9_350.0)  # amber again
    assert [e["level"] for e in events] == ["amber", "amber"]


def test_a_halt_is_announced(rm, events):
    rm.update_equity(8_900.0)  # 11%: past the limit
    assert rm._halt
    assert events[-1]["level"] == "halt"
    assert "drawdown" in events[-1]["reason"]


def test_a_listener_that_raises_never_touches_the_gate(rm):
    from risk import manager as risk_manager

    def boom(_event):
        raise RuntimeError("listener bug")

    risk_manager.add_threshold_listener(boom)
    try:
        rm.update_equity(8_900.0)
    finally:
        risk_manager.remove_threshold_listener(boom)
    assert rm._halt, "a broken listener must not stop the halt"


# ── the bus path: enqueue only, drained outside the callback ─────────────────


def test_the_trigger_enqueues_and_the_drain_delivers_safe_fields_only():
    from ai.bus.agent_bus import AgentBus
    from ai.bus.risk_threshold import create_risk_threshold_notice

    delivered: list[dict] = []
    notice = create_risk_threshold_notice(AgentBus(), delivered.append)
    notice.publish({"level": "amber", "drawdown_pct": 6.5, "limit_pct": 10.0, "threshold_pct": 6.0, "reason": "x"})
    assert delivered == [], "the bus callback must not deliver; only the drain does"
    assert notice.drain() == 1
    assert delivered[0]["level"] == "amber" and delivered[0]["drawdown_pct"] == 6.5
    notice.publish({"level": "launch_missiles", "drawdown_pct": "lots"})
    assert notice.drain() == 0, "an event that is not a risk threshold never reaches a user"


# ── the feed and the route ────────────────────────────────────────────────────


def _client(monkeypatch):
    monkeypatch.setenv("SECURITY_JWT_SECRET", _SECRET)
    from api.chat import router

    app = FastAPI()
    app.include_router(router)
    return TestClient(app, raise_server_exceptions=False)


def _auth(sub: str) -> dict:
    now = int(time.time())
    token = jwt.encode({"sub": sub, "role": "trader", "exp": now + 3600, "iat": now, "type": "access"}, _SECRET)
    return {"Authorization": f"Bearer {token}"}


def test_a_notice_waits_for_each_user_until_they_have_seen_it(monkeypatch):
    from ai.assistant import proactive

    proactive.post({"level": "amber", "drawdown_pct": 6.5, "limit_pct": 10.0, "threshold_pct": 6.0})
    client = _client(monkeypatch)
    alice = client.get("/api/chat/notices", headers=_auth("alice")).json()["notices"]
    assert len(alice) == 1
    text = alice[0]["text"]
    assert "6.5%" in text and "10.0%" in text and "halt" in text.lower()
    assert alice[0]["level"] == "amber" and alice[0]["source"] == "risk_manager"

    seen = client.post("/api/chat/notices/seen", json={"ids": [alice[0]["id"]]}, headers=_auth("alice"))
    assert seen.json()["marked"] == 1
    assert client.get("/api/chat/notices", headers=_auth("alice")).json()["notices"] == []
    assert len(client.get("/api/chat/notices", headers=_auth("bob")).json()["notices"]) == 1, "bob has not seen it"


def test_the_notices_route_requires_a_signed_in_user(monkeypatch):
    client = _client(monkeypatch)
    assert client.get("/api/chat/notices").status_code == 401


def test_a_notice_is_pushed_live_when_a_pusher_is_installed():
    from ai.assistant import proactive

    pushed: list[dict] = []
    proactive.set_pusher(pushed.append)
    try:
        proactive.post({"level": "halt", "drawdown_pct": 11.0, "limit_pct": 10.0, "reason": "auto_halt:drawdown"})
    finally:
        proactive.set_pusher(None)
    assert pushed and pushed[0]["type"] == "ai_notice" and pushed[0]["data"]["level"] == "halt"


# ── end to end: a real RiskManager, a real AgentBus, the startup wiring ──────


def test_end_to_end_from_update_equity_to_the_users_ai_surface(rm, monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from ai.bus.agent_bus import AgentBus
    from core.startup_factories import init_ai_risk_notices

    state = SimpleNamespace(ai_agent_bus=AgentBus())
    wiring = asyncio.run(init_ai_risk_notices(state))
    try:
        rm.update_equity(9_350.0)  # past amber
        client = _client(monkeypatch)
        notices = client.get("/api/chat/notices", headers=_auth("carol")).json()["notices"]
        assert [n["level"] for n in notices] == ["amber"]
    finally:
        wiring.close()


# ── edges: what never becomes a notice ───────────────────────────────────────


@pytest.mark.parametrize(
    "event",
    [
        "not a dict",
        {"level": "amber", "drawdown_pct": True, "limit_pct": 10.0},
        {"level": "amber", "drawdown_pct": float("inf"), "limit_pct": 10.0},
        {"level": "halt", "drawdown_pct": 11.0},
    ],
)
def test_a_malformed_event_is_refused_before_the_bus(event):
    from ai.bus.agent_bus import AgentBus
    from ai.bus.risk_threshold import create_risk_threshold_notice

    delivered: list[dict] = []
    notice = create_risk_threshold_notice(AgentBus(), delivered.append)
    assert notice.publish(event) is False
    assert notice.drain() == 0 and delivered == []


def test_a_closed_notice_publishes_and_drains_nothing():
    from ai.bus.agent_bus import AgentBus
    from ai.bus.risk_threshold import create_risk_threshold_notice

    delivered: list[dict] = []
    notice = create_risk_threshold_notice(AgentBus(), delivered.append)
    notice.close()
    notice.close()  # idempotent
    assert notice.publish({"level": "halt", "drawdown_pct": 11.0, "limit_pct": 10.0}) is False
    assert notice.drain() == 0 and delivered == []


def test_a_long_reason_is_truncated_and_threshold_is_optional():
    from ai.bus.agent_bus import AgentBus
    from ai.bus.risk_threshold import create_risk_threshold_notice

    delivered: list[dict] = []
    notice = create_risk_threshold_notice(AgentBus(), delivered.append)
    notice.publish({"level": "halt", "drawdown_pct": 11.0, "limit_pct": 10.0, "reason": "x" * 500})
    notice.drain()
    assert len(delivered[0]["reason"]) == 160 and "threshold_pct" not in delivered[0]


def test_the_feed_refuses_what_is_not_a_threshold_and_survives_a_broken_pusher():
    from ai.assistant import proactive

    assert proactive.post({"level": "info"}) is None

    def boom(_msg):
        raise RuntimeError("socket gone")

    proactive.set_pusher(boom)
    posted = proactive.post({"level": "halt", "drawdown_pct": 11.0, "limit_pct": 10.0})
    assert posted is not None, "a failed live push must not lose the queued notice"
    assert "halted" in posted["text"] and "()" not in posted["text"]
    assert proactive.mark_seen("dave", ["no-such-id", posted["id"]]) == 1
    assert proactive.unseen_for("dave") == []


def test_the_feed_is_bounded():
    from ai.assistant import proactive

    for _ in range(proactive.MAX_NOTICES + 10):
        proactive.post({"level": "amber", "drawdown_pct": 6.5, "limit_pct": 10.0, "threshold_pct": 6.0})
    assert len(proactive.unseen_for("erin")) == proactive.MAX_NOTICES


def test_without_an_agent_bus_the_wiring_declines_quietly():
    import asyncio
    from types import SimpleNamespace

    from core.startup_factories import init_ai_risk_notices

    assert asyncio.run(init_ai_risk_notices(SimpleNamespace(ai_agent_bus=None))) is None
