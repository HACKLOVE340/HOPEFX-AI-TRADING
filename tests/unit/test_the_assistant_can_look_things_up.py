# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_the_assistant_can_look_things_up.py
====================================================
Tier 3.1 (owner-approved roadmap, 2026-10-02): the chat assistant could only
talk. It can now call three READ-ONLY tools mid-conversation — the XAUUSD
chart, the user's risk snapshot, the user's balance — and every call goes
through the SAME authenticated HTTP endpoint a person's browser calls, as that
person, inside the same app: same middleware, same auth, same plan gates.

What is pinned here, because each is a way this goes wrong:

* **The real endpoint answers.** A fake broker on app state supplies numbers;
  the tool returns exactly what ``GET /api/trading/risk`` computed from them.
* **As the user, not as the platform.** A free-plan user asking for their
  balance gets the plan refusal ``GET /api/billing/balance`` gives that user.
* **The model chooses, the platform permits.** It may only pick the three chat
  tools. ``markets_execution.place_order`` and ``assistant.recall_memory``
  (which would read other users' remembered turns) are refused and NOTHING
  runs.
* **The model never supplies a credential.** The caller is bound per request
  by the route; a tool call with no bound caller refuses.
* **Results are data, not instructions** — fenced into the prompt — and the
  scaffolding never enters the conversation history.
* **Bounded.** At most three tool calls per turn, then a final answer.
"""

from __future__ import annotations

import json
import re
import time
from types import SimpleNamespace

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

_SECRET = "test-only-jwt-secret-key-minimum-32-chars!!"  # pragma: allowlist secret


def _token(sub: str, role: str = "trader") -> str:
    now = int(time.time())
    return jwt.encode({"sub": sub, "role": role, "exp": now + 3600, "iat": now, "type": "access"}, _SECRET)


class Script:
    """Stands in for the model: replies in order, records every prompt."""

    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.prompts: list[list[dict]] = []

    async def __call__(self, agent, messages, *, update_history, role="reasoning", images=()):
        self.prompts.append([dict(m) for m in messages])
        text = self.replies.pop(0) if self.replies else "Done."
        agent.last_response = SimpleNamespace(
            provider="scripted", model="m", downgraded_from=None, cost_usd=0.0, cached=False, text=text
        )
        if update_history:
            agent._history.append({"role": "assistant", "content": text})
        return text, None


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("SECURITY_JWT_SECRET", _SECRET)
    monkeypatch.setenv("AI_QUOTA_ENABLED", "false")
    from ai.assistant import routing
    from api.billing import router as billing_router
    from api.chat import router as chat_router
    from api.status import router as status_router
    from api.trading import router as trading_router

    monkeypatch.setattr(routing, "can_answer", lambda role: True)
    import api.chat as chat_mod

    monkeypatch.setattr(chat_mod, "_agents", type(chat_mod._agents)(), raising=False)
    application = FastAPI()
    for r in (chat_router, trading_router, billing_router, status_router):
        application.include_router(r)
    return application


@pytest.fixture
def broker(monkeypatch):
    account = SimpleNamespace(balance=5000.0, equity=4900.0, margin_used=245.0, daily_pnl=-100.0)
    fake = SimpleNamespace(
        get_account_info=lambda: account,
        get_positions=lambda: [object()],
        get_equity_history=lambda: [],
    )
    monkeypatch.setattr("api.trading.app_state", SimpleNamespace(broker=fake, price_engine=None))

    async def _resolve(user_id):
        return SimpleNamespace(broker=fake, isolated=False, reason=None)

    # The risk route resolves the account through the registry (api.trading._resolve_account).
    monkeypatch.setattr("api.trading._resolve_account", _resolve)
    return account


def _chat(app, sub, message, script, monkeypatch):
    from brain.llm_agent import LLMAgent

    monkeypatch.setattr(LLMAgent, "_call_gateway", lambda self, *a, **k: script(self, *a, **k))
    client = TestClient(app, raise_server_exceptions=False)
    resp = client.post(
        "/api/chat",
        json={"message": message, "session_id": f"s-{sub}"},
        headers={"Authorization": f"Bearer {_token(sub)}"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_risk_comes_from_the_real_endpoint_as_the_user(app, broker, monkeypatch):
    script = Script('<tool_call>{"tool": "risk_status"}</tool_call>', "Your equity is 4,900 with one open position.")
    body = _chat(app, "u-risk", "what's my current risk?", script, monkeypatch)

    [call] = body["tools"]
    assert call["tool"] == "assistant.risk_status" and call["ok"] is True
    data = call["data"]
    assert data["endpoint"] == "/api/trading/risk"
    assert data["result"]["equity"] == 4900.0 and data["result"]["open_positions"] == 1
    assert data["result"]["available"] is True
    assert body["response"].startswith("Your equity is 4,900")
    # The second model call saw the result — fenced as data.
    second = "\n".join(m["content"] for m in script.prompts[1])
    assert "4900" in second
    assert re.search(r"<untrusted|BEGIN UNTRUSTED|tool_result", second, re.I), "tool result was not fenced"


def test_platform_status_comes_from_the_real_status_surface(app, broker, monkeypatch):
    script = Script('<tool_call>{"tool": "platform_status"}</tool_call>', "The platform status is available.")
    body = _chat(app, "u-status", "is the platform healthy?", script, monkeypatch)

    [call] = body["tools"]
    assert call["tool"] == "assistant.platform_status"
    assert call["ok"] is True
    data = call["data"]
    assert data["endpoint"] == "/api/status"
    assert data["result"]["status"] in {"healthy", "degraded", "unhealthy"}
    assert "components" in data["result"]


def test_recent_incidents_uses_the_real_incident_endpoint(app, broker, monkeypatch):
    script = Script(
        '<tool_call>{"tool": "recent_incidents", "params": {"limit": 5}}</tool_call>',
        "I checked the recent incident history.",
    )
    body = _chat(app, "u-incidents", "were there recent platform incidents?", script, monkeypatch)

    [call] = body["tools"]
    assert call["tool"] == "assistant.recent_incidents"
    assert call["ok"] is True
    assert call["data"]["endpoint"] == "/api/status/incidents"
    assert "incidents" in call["data"]["result"]


def test_balance_is_refused_by_the_users_own_plan(app, broker, monkeypatch):
    """A free user's assistant gets the 403 the free user gets. Same gate."""
    script = Script('<tool_call>{"tool": "account_balance"}</tool_call>', "Your plan does not include balances.")
    body = _chat(app, "u-free", "what's my balance?", script, monkeypatch)
    [call] = body["tools"]
    assert call["tool"] == "assistant.account_balance"
    assert call["ok"] is False
    assert call["data"]["status"] == 403
    assert "PLAN_LIMIT_EXCEEDED" in json.dumps(call["data"])


def test_the_chart_is_real_history_labelled_with_its_age(app, broker, monkeypatch):
    script = Script(
        '<tool_call>{"tool": "market_chart", "params": {"symbol": "XAUUSD", "timeframe": "1d", "limit": 30}}</tool_call>',
        "Here is gold.",
    )
    body = _chat(app, "u-chart", "show me the gold chart", script, monkeypatch)
    [call] = body["tools"]
    assert call["ok"] is True, call
    data = call["data"]
    assert data["endpoint"].startswith("/api/trading/ohlcv/XAUUSD")
    assert len(data["bars"]) == 30
    assert data["summary"]["last_close"] == data["bars"][-1]["close"]
    assert data["summary"]["as_of"], "a chart without its date is a stale value presented as current"
    assert data["summary"]["stale"] is True, "committed history is months old and must say so"
    # The model gets the summary, not 30 raw bars.
    assert '"bars"' not in "\n".join(m["content"] for m in script.prompts[1])


def test_chart_marks_future_dated_source_timestamp_stale(monkeypatch):
    from datetime import UTC, datetime, timedelta

    from ai.departments import assistant_ops

    future = (datetime.now(UTC) + timedelta(minutes=5)).isoformat()
    monkeypatch.setattr(
        assistant_ops,
        "_fetch",
        lambda *_args, **_kwargs: {
            "available": True,
            "endpoint": "/api/trading/ohlcv/XAUUSD",
            "result": [{"timestamp": future, "open": 1, "high": 2, "low": 1, "close": 2}],
        },
    )

    result = assistant_ops.market_chart(operator="u-chart")

    assert result["summary"]["as_of"] == future
    assert result["summary"]["stale"] is True


def test_chart_refuses_an_endpoint_response_with_no_usable_bars(monkeypatch):
    from ai.departments import assistant_ops

    monkeypatch.setattr(
        assistant_ops,
        "_fetch",
        lambda *_args, **_kwargs: {
            "available": True,
            "endpoint": "/api/trading/ohlcv/XAUUSD",
            "result": [None, "invalid"],
        },
    )

    result = assistant_ops.market_chart(operator="u-chart")

    assert result["available"] is False
    assert result["reason"] == "the endpoint returned no usable bars"


@pytest.mark.parametrize("tool", ["markets_execution.place_order", "assistant.recall_memory", "drop_tables"])
def test_the_model_cannot_choose_anything_else(app, broker, monkeypatch, tool):
    from ai.tools import bus as bus_mod

    invoked: list[str] = []
    original = bus_mod.ToolBus.invoke

    def spy(self, name, **kw):
        invoked.append(name)
        return original(self, name, **kw)

    monkeypatch.setattr(bus_mod.ToolBus, "invoke", spy)
    call = json.dumps({"tool": tool, "params": {"symbol": "XAUUSD", "side": "buy", "quantity": 1}})
    script = Script(f"<tool_call>{call}</tool_call>", "I cannot do that.")
    body = _chat(app, "u-forbid", "buy one lot of gold", script, monkeypatch)
    assert invoked == [], f"{tool} reached the bus"
    [outcome] = body["tools"]
    assert outcome["ok"] is False and "not available" in outcome["error"]


def test_at_most_three_tool_calls_then_an_answer(app, broker, monkeypatch):
    ask = '<tool_call>{"tool": "risk_status"}</tool_call>'
    script = Script(ask, ask, ask, "Final answer from what I have.")
    body = _chat(app, "u-loop", "keep checking my risk", script, monkeypatch)
    assert len(body["tools"]) == 3
    assert body["response"] == "Final answer from what I have."
    assert len(script.prompts) == 4, "three lookups, then one answer — never more model calls"
    # The fourth call offered no tools.
    assert "## Tools you may call" not in "\n".join(m["content"] for m in script.prompts[3])


def test_a_model_that_keeps_asking_gets_no_fourth_tool(app, broker, monkeypatch):
    ask = '<tool_call>{"tool": "risk_status"}</tool_call>'
    script = Script(ask, ask, ask, ask, ask, ask)
    body = _chat(app, "u-stubborn", "keep checking my risk", script, monkeypatch)
    assert len(body["tools"]) == 3
    assert "<tool_call>" not in body["response"]
    assert "could not finish" in body["response"]
    assert len(script.prompts) == 4


def test_a_plain_question_costs_one_call_and_keeps_history_clean(app, broker, monkeypatch):
    script = Script("Gold is a precious metal.")
    body = _chat(app, "u-plain", "what is gold?", script, monkeypatch)
    assert body["tools"] == []
    assert len(script.prompts) == 1
    import api.chat as chat_mod

    agent = next(a for k, a in chat_mod._agents.items() if "u-plain" in str(k))
    contents = [m["content"] for m in agent._history]
    assert contents[-2:] == ["what is gold?", "Gold is a precious metal."]


def test_tool_scaffolding_never_enters_history(app, broker, monkeypatch):
    script = Script('<tool_call>{"tool": "risk_status"}</tool_call>', "Equity 4,900.")
    _chat(app, "u-hist", "my risk?", script, monkeypatch)
    import api.chat as chat_mod

    agent = next(a for k, a in chat_mod._agents.items() if "u-hist" in str(k))
    joined = "\n".join(m["content"] for m in agent._history)
    assert "<tool_call>" not in joined and "UNTRUSTED" not in joined.upper()
    assert [m["content"] for m in agent._history][-2:] == ["my risk?", "Equity 4,900."]


def test_without_a_bound_caller_a_tool_refuses():
    from ai.departments import assistant_ops

    out = assistant_ops.risk_status(operator="anyone")
    assert out["available"] is False and "signed-in" in out["reason"]


def test_a_bound_caller_for_another_user_is_refused():
    from ai.assistant import caller as caller_mod
    from ai.departments import assistant_ops

    fake = caller_mod.UserCaller(app=None, token="t", subject="alice", client_host="x", loop=None)
    with caller_mod.bound(fake):
        out = assistant_ops.risk_status(operator="mallory")
    assert out["available"] is False and "another user" in out["reason"]


def test_repeated_refusals_of_the_assistants_lookups_are_noticed(monkeypatch):
    from datetime import UTC, datetime

    from ai.awareness import watchers
    from core.app_state import app_state

    now = datetime.now(UTC).isoformat()
    entries = [{"at": now, "tool": "assistant.risk_status", "allowed": False, "reason_codes": ["tool_disabled"]}] * 3
    monkeypatch.setattr(app_state, "ai_tool_bus", SimpleNamespace(audit=lambda: entries), raising=False)
    seen = watchers._watch_chat_lookups_refused()
    assert seen is not None and seen.trigger == "chat_lookups_refused" and "tool_disabled" in seen.summary

    monkeypatch.setattr(app_state, "ai_tool_bus", SimpleNamespace(audit=lambda: entries[:1]), raising=False)
    assert watchers._watch_chat_lookups_refused() is None, "one refusal is a user, not a broken gate"


def test_the_assistant_department_offers_only_read_only_tools():
    from ai.departments import DEPARTMENTS
    from core.ai_tool_permissions import ToolRisk

    dept = DEPARTMENTS["assistant"]
    assert {a.name for a in dept.actions} == {
        "assistant.market_chart",
        "assistant.risk_status",
        "assistant.account_balance",
        "assistant.platform_status",
        "assistant.recent_incidents",
        "assistant.internal_research",
        # card-only (agentic.CARD_TOOLS): the selector runs it, the model is never offered it
        "assistant.model_health",
        "assistant.trade_history",
        "assistant.equity_curve",
    }
    assert all(a.risk is ToolRisk.READ_ONLY and a.handler is not None for a in dept.actions)
