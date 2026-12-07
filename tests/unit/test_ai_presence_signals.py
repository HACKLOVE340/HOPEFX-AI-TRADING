"""WP-9: presence signals are real measurements, absent when unmeasured, and gated."""

from __future__ import annotations

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ai.ledger import decisions
from api import ai_presence_signals as sig
from api.auth import TokenPayload, get_current_user


def _user(role: str) -> TokenPayload:
    return TokenPayload(sub="u1", role=role)  # type: ignore[call-arg]


@pytest.fixture(autouse=True)
def _clean_ledger(monkeypatch):
    monkeypatch.setattr(decisions, "_ENTRIES", type(decisions._ENTRIES)(maxlen=50))

    async def _no_risk(user):
        return {"status": "absent", "value": None, "source": "test", "at": None, "reason": "stubbed"}

    monkeypatch.setattr(sig, "read_risk", _no_risk)


def _client(role: str | None) -> TestClient:
    app = FastAPI()
    app.include_router(sig.router)
    if role is not None:
        app.dependency_overrides[get_current_user] = lambda: _user(role)
    return TestClient(app)


def test_requires_authentication():
    assert _client(None).get("/api/ai/presence/signals").status_code in (401, 403)


def test_refuses_a_role_below_the_single_constant():
    assert sig.PRESENCE_ROLE == "superadmin"
    assert _client("admin").get("/api/ai/presence/signals").status_code == 403


def test_empty_process_reports_absence_not_defaults():
    body = _client("superadmin").get("/api/ai/presence/signals").json()
    assert body["refusals"]["value"] == [] and body["refusals"]["at"] is None
    assert body["latest_event"]["status"] == "absent" and body["latest_event"]["value"] is None
    assert body["vision"]["value"] == {"available": False, "providers": []}
    assert body["learning_loop"]["status"] == "absent" and body["learning_loop"]["value"] is None
    assert body["risk"]["value"] is None
    assert {s["status"] for s in body["unrecorded_refusal_sources"]} == {"absent"}


def test_a_real_refusal_is_reported_with_time_and_source():
    decisions.refuse(
        actor="risk.manager",
        actor_kind="system",
        authority_tier="execute",
        context="size a long position in XAUUSD",
        options=("size the position", "refuse"),
        by="daily_loss_limit",
        evidence={},
    )
    body = _client("superadmin").get("/api/ai/presence/signals").json()
    ref = body["refusals"]
    assert ref["status"] == "measured" and ref["source"] == "ai.ledger.decisions"
    assert ref["value"][0]["refused_by"] == "daily_loss_limit"
    assert ref["at"] and ref["age_ms"] >= 0
    assert body["latest_event"]["value"]["kind"] == "refusal"


def test_response_names_no_visual_state():
    body = _client("superadmin").get("/api/ai/presence/signals").json()
    text = str(body).lower()
    for word in ("mode", "mood", "face", "head", "worried", "panick"):
        assert word not in text


def test_refusal_pushes_a_content_free_frame(monkeypatch):
    sent = []

    class _Mgr:
        async def broadcast(self, channel, msg):
            sent.append((channel, msg))

    import api.ws_live as ws

    monkeypatch.setattr(ws, "_manager", _Mgr())

    async def go():
        decisions.refuse(
            actor="t",
            actor_kind="system",
            authority_tier="execute",
            context="c",
            options=("a", "refuse"),
            by="ctl",
            evidence={},
        )
        await asyncio.sleep(0)

    asyncio.run(go())
    assert sent == [("alerts", {"type": "presence_signals_changed"})]


def test_a_failing_listener_cannot_change_the_record():
    def boom(_):
        raise RuntimeError("x")

    decisions.add_listener(boom)
    try:
        entry = decisions.refuse(
            actor="t",
            actor_kind="system",
            authority_tier="execute",
            context="c",
            options=("a", "refuse"),
            by="ctl",
            evidence={},
        )
    finally:
        decisions.remove_listener(boom)
    assert entry.refused and decisions.entries(refused_only=True)[-1].id == entry.id
