"""The chat's card comes from the deterministic selector, not from the model.

A 1B model on a weak CPU takes tens of seconds and picks the wrong tool often
(docs/ai/GENERATIVE_UI.md). So the read-only lookup the words ask for runs
beside the model, its card is streamed as a ``card`` frame as soon as it is
read, and the ``done`` frame (and the saved turn) carries it, also when no
model answers at all. Before this change the offline ``done`` frame was
hard-coded ``"tools": []``: the lookup ran, and its result reached the user
only as prose.

Outcomes here are SYNTHETIC; nothing is a market price or a balance.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user

READ_AT = "2026-12-07T10:00:00+00:00"


def synthetic_risk_outcome() -> dict:
    from ai.generative_ui.validator import attach

    outcome = {
        "tool": "assistant.risk_status",
        "ok": True,
        "error": None,
        "source": "selector",
        "data": {
            "endpoint": "/api/trading/risk",
            "status": 200,
            "available": True,
            "result": {"balance": 1000.0, "equity": 1000.0, "open_positions": 0},
        },
    }
    attach([outcome], read_at=READ_AT)
    return outcome


@pytest.fixture()
def client():
    from api.chat import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="card-user")
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr("ai.memory.conversation.try_remember_user_message", lambda **_: None)
    monkeypatch.setattr("ai.memory.conversation.try_remember_assistant_reply", lambda **_: None)
    monkeypatch.setattr("ai.memory.tiers.end_turn", lambda *_a, **_k: None)
    monkeypatch.setattr("ai.assistant.workbench.conversation_message", lambda message, *_a, **_k: message)


def _lines(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


async def _fake_prefetch(message, caller):
    return synthetic_risk_outcome()


def test_the_offline_done_frame_carries_the_lookup_and_its_card(client):
    with (
        patch("ai.assistant.routing.can_answer", return_value=False),
        patch("ai.assistant.routing.routing_status", return_value={"detail": "No model."}),
        patch("ai.generative_ui.chat_cards.prefetch", _fake_prefetch),
    ):
        r = client.post("/api/chat/stream", json={"message": "what is my drawdown?"})
    done = _lines(r)[-1]
    assert done["type"] == "done" and done["mode"] == "offline"
    assert [t["tool"] for t in done["tools"]] == ["assistant.risk_status"]
    assert done["tools"][0]["ui"]["component"] == "metric_card"


def test_a_card_frame_arrives_before_the_model_finishes(client):

    async def slow_converse(agent, message, images, *, caller, emit, extra_context=None):
        await asyncio.sleep(0.3)  # the model is still thinking when the card is ready
        await emit("Your risk is flat.")
        return SimpleNamespace(
            text="Your risk is flat.",
            mode="model",
            provider="p",
            model="m",
            grounded=True,
            notice=None,
            images_seen=None,
            tools=[],
        )

    with (
        patch("ai.assistant.routing.can_answer", return_value=True),
        patch("api.chat._get_agent", return_value=(object(), "card-user")),
        patch("ai.assistant.service.converse_stream", slow_converse),
        patch("ai.generative_ui.chat_cards.prefetch", _fake_prefetch),
    ):
        r = client.post("/api/chat/stream", json={"message": "what is my drawdown?"})
    lines = _lines(r)
    kinds = [line["type"] for line in lines]
    assert "card" in kinds
    assert kinds.index("card") < kinds.index("delta")
    card = lines[kinds.index("card")]["tool"]
    assert card["ui"]["component"] == "metric_card"
    done = lines[-1]
    assert [t["tool"] for t in done["tools"]] == ["assistant.risk_status"]


def test_the_same_tool_is_never_carded_twice(client):
    model_outcome = synthetic_risk_outcome()
    model_outcome.pop("source")
    model_outcome.pop("ui")

    async def converse(agent, message, images, *, caller, emit, extra_context=None):
        await emit("ok")
        return SimpleNamespace(
            text="ok",
            mode="model",
            provider="p",
            model="m",
            grounded=True,
            notice=None,
            images_seen=None,
            tools=[model_outcome],
        )

    with (
        patch("ai.assistant.routing.can_answer", return_value=True),
        patch("api.chat._get_agent", return_value=(object(), "card-user")),
        patch("ai.assistant.service.converse_stream", converse),
        patch("ai.generative_ui.chat_cards.prefetch", _fake_prefetch),
    ):
        r = client.post("/api/chat/stream", json={"message": "what is my drawdown?"})
    done = _lines(r)[-1]
    assert [t["tool"] for t in done["tools"]] == ["assistant.risk_status"]
    assert "source" not in done["tools"][0]  # the model's own outcome wins
    assert done["tools"][0]["ui"]["component"] == "metric_card"


def test_no_card_is_built_for_an_order_request():
    from ai.assistant.retrieval import lookup_selection

    assert lookup_selection("buy 2 lots of gold now") is None
    assert lookup_selection("close all my positions") is None
    assert lookup_selection("withdraw 500 to my bank") is None


def test_one_selector_serves_every_path():
    from ai.assistant.agentic import CARD_TOOLS, CHAT_TOOLS
    from ai.assistant.retrieval import lookup_intent
    from ai.generative_ui.intent import SELECTABLE_TOOLS, select

    # Selector-only card lookups are selectable too; the model is offered CHAT_TOOLS only.
    assert set(SELECTABLE_TOOLS) == set(CHAT_TOOLS) | set(CARD_TOOLS)
    assert not set(CHAT_TOOLS) & set(CARD_TOOLS)
    from pathlib import Path

    cases = json.loads(Path("ai/evals/cases/chat_tool_selection_v1.json").read_text(encoding="utf-8"))["cases"]
    for case in cases:
        chosen = select(case["message"]).tool
        offline = lookup_intent(case["message"])
        assert offline == (chosen if chosen != "internal_research" else None), case["id"]


# ── chat_cards unit behaviour ─────────────────────────────────────────────────


def test_prefetch_needs_a_signed_in_caller_and_never_raises(monkeypatch):
    from ai.generative_ui import chat_cards

    assert asyncio.run(chat_cards.prefetch("what is my balance?", None)) is None

    async def boom(*_a, **_k):
        raise RuntimeError("lookup exploded")

    monkeypatch.setattr("ai.assistant.retrieval.lookup_outcome", boom)
    assert asyncio.run(chat_cards.prefetch("what is my balance?", object())) is None

    async def nothing(*_a, **_k):
        return None

    monkeypatch.setattr("ai.assistant.retrieval.lookup_outcome", nothing)
    assert asyncio.run(chat_cards.prefetch("hello", object())) is None


def test_prefetch_marks_its_outcome_and_cards_it(monkeypatch):
    from ai.generative_ui import chat_cards

    raw = synthetic_risk_outcome()
    raw.pop("ui")
    raw.pop("source")

    async def found(*_a, **_k):
        return dict(raw)

    monkeypatch.setattr("ai.assistant.retrieval.lookup_outcome", found)
    out = asyncio.run(chat_cards.prefetch("what is my drawdown?", object()))
    assert out["source"] == "selector"
    assert out["ui"]["component"] == "metric_card"


def test_settle_waits_a_bounded_time_and_never_raises():
    from ai.generative_ui.chat_cards import settle

    async def scenario():
        assert await settle(None) is None
        slow = asyncio.create_task(asyncio.sleep(5, result={"tool": "x"}))
        assert await settle(slow, timeout_s=0.01) is None
        assert not slow.cancelled()  # shielded: a late card is not thrown away
        slow.cancel()
        quick = asyncio.create_task(asyncio.sleep(0, result={"tool": "y"}))
        assert await settle(quick) == {"tool": "y"}

        async def fails():
            raise ValueError("no")

        assert await settle(asyncio.create_task(fails())) is None

    asyncio.run(scenario())


def test_a_fast_model_does_not_cost_the_turn_its_card():
    """Measured 2026-12-07: GET /api/status took >2 s in-process, the stub model
    answered first, and a 2 s settle dropped the card from the done frame. The
    lookup is already bounded by PREFETCH_TIMEOUT_S; settling waits that long."""
    from ai.generative_ui.chat_cards import PREFETCH_TIMEOUT_S, settle

    async def scenario():
        late = asyncio.create_task(asyncio.sleep(2.3, result={"tool": "late"}))
        return await settle(late)

    assert PREFETCH_TIMEOUT_S > 2.3
    assert asyncio.run(scenario()) == {"tool": "late"}


def test_merge_keeps_unrecognised_entries_and_puts_the_selector_card_first():
    from ai.generative_ui.chat_cards import merge

    pre = synthetic_risk_outcome()
    other = {"tool": "assistant.platform_status", "ok": False, "data": None, "error": "refused"}
    out = merge(["legacy-string", other], pre)
    assert out[0] is pre
    assert "legacy-string" in out
    assert merge(None, None) == []
