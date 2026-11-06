# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
tests/unit/test_assistant_tools_refuse_honestly.py
===================================================
The edges of the chat assistant's lookups (``ai/departments/assistant_ops.py``,
``ai/assistant/caller.py``), each of which must end in an honest refusal — never
in numbers — because a model repeats whatever a tool hands it as fact:

* a malformed symbol, timeframe or bar count is refused or clamped before any
  request is made;
* a request that fails, a route that answers with an error, and a balance the
  platform could not read are ``available: false`` with a reason;
* a caller is only ever built from the request's own credential, and refuses to
  run on the event loop it would deadlock.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request

pytestmark = pytest.mark.unit


class FakeCaller:
    """A bound caller whose endpoint answers are scripted."""

    def __init__(self, subject: str, answers: dict[str, tuple[int, object]] | None = None, boom: bool = False):
        self.subject = subject
        self.answers = answers or {}
        self.boom = boom
        self.requests: list[tuple[str, dict]] = []

    def get(self, path, params=None):
        self.requests.append((path, dict(params or {})))
        if self.boom:
            raise TimeoutError("slow")
        return self.answers.get(path.split("?")[0], (404, {"detail": "not found"}))


@pytest.fixture
def bind():
    from ai.assistant import caller as caller_mod

    def _bind(fake):
        return caller_mod.bound(fake)

    return _bind


def test_a_bad_symbol_is_refused_before_any_request(bind):
    from ai.departments import assistant_ops

    fake = FakeCaller("u")
    with bind(fake):
        out = assistant_ops.market_chart(operator="u", symbol="XAU; DROP TABLE")
    assert out["available"] is False and fake.requests == []


def test_a_bad_timeframe_is_refused_before_any_request(bind):
    from ai.departments import assistant_ops

    fake = FakeCaller("u")
    with bind(fake):
        out = assistant_ops.market_chart(operator="u", timeframe="1y")
    assert out["available"] is False and "timeframe" in out["reason"] and fake.requests == []


def test_a_bar_count_is_clamped_and_a_junk_one_defaults(bind):
    from ai.departments import assistant_ops

    fake = FakeCaller("u", {"/api/trading/ohlcv/XAUUSD": (200, [])})
    with bind(fake):
        assistant_ops.market_chart(operator="u", limit=100_000)
        assistant_ops.market_chart(operator="u", limit="lots")
    assert [p["limit"] for _path, p in fake.requests] == [200, 60]


def test_no_bars_is_not_a_chart(bind):
    from ai.departments import assistant_ops

    with bind(FakeCaller("u", {"/api/trading/ohlcv/XAUUSD": (200, [])})):
        out = assistant_ops.market_chart(operator="u")
    assert out["available"] is False and "no bars" in out["reason"]


def test_a_route_error_reaches_the_model_as_the_routes_own_reason(bind):
    from ai.departments import assistant_ops

    answer = (503, {"detail": {"error": "ohlcv_unavailable", "message": "configure a feed"}})
    with bind(FakeCaller("u", {"/api/trading/ohlcv/XAUUSD": answer})):
        out = assistant_ops.market_chart(operator="u", timeframe="1h")
    assert out["available"] is False and out["status"] == 503
    assert out["reason"]["error"] == "ohlcv_unavailable"


def test_a_failed_request_is_not_a_reading(bind):
    from ai.departments import assistant_ops

    with bind(FakeCaller("u", boom=True)):
        out = assistant_ops.risk_status(operator="u")
    assert out["available"] is False and "TimeoutError" in out["reason"]


def test_a_risk_placeholder_is_not_a_reading(bind):
    from ai.departments import assistant_ops

    body = {"available": False, "reason": "no broker is connected", "equity": 0.0}
    with bind(FakeCaller("u", {"/api/trading/risk": (200, body)})):
        out = assistant_ops.risk_status(operator="u")
    assert out["available"] is False and out["reason"] == "no broker is connected"


def test_an_unread_balance_is_not_zero(bind):
    from ai.departments import assistant_ops

    body = {"balance": 0.0, "balance_known": False, "source": None}
    with bind(FakeCaller("u", {"/api/billing/balance": (200, body)})):
        out = assistant_ops.account_balance(operator="u")
    assert out["available"] is False and "not zero" in out["reason"]


def test_a_read_balance_passes_its_source_split_through(bind):
    from ai.departments import assistant_ops

    body = {"balance": 12.5, "balance_known": True, "source": "broker", "sources_agree": False}
    with bind(FakeCaller("u", {"/api/billing/balance": (200, body)})):
        out = assistant_ops.account_balance(operator="u")
    assert out["available"] is True and out["result"]["sources_agree"] is False


@pytest.mark.parametrize(
    ("value", "expect_year"),
    [(1_700_000_000, 2023), (1_700_000_000_000, 2023), ("2026-03-25T00:00:00Z", 2026), ("2026-03-25", 2026)],
)
def test_bar_timestamps_in_every_shape_the_route_serves(value, expect_year):
    from ai.departments import assistant_ops

    parsed = assistant_ops._as_datetime(value)
    assert parsed is not None and parsed.year == expect_year and parsed.tzinfo is not None


def test_an_unparseable_timestamp_makes_the_chart_stale_not_fresh(bind):
    from ai.departments import assistant_ops

    bars = [{"timestamp": "yesterday-ish", "open": 1, "high": 2, "low": 0.5, "close": 1.5}] * 12
    with bind(FakeCaller("u", {"/api/trading/ohlcv/XAUUSD": (200, bars)})):
        out = assistant_ops.market_chart(operator="u")
    assert out["summary"]["as_of"] is None and out["summary"]["stale"] is True


def test_missing_chart_extrema_remain_unknown(bind):
    from ai.departments import assistant_ops

    now = int(datetime.now(UTC).timestamp())
    bars = [{"timestamp": now, "open": 1, "high": None, "low": None, "close": 1.5}] * 12
    with bind(FakeCaller("u", {"/api/trading/ohlcv/XAUUSD": (200, bars)})):
        out = assistant_ops.market_chart(operator="u", timeframe="1h")
    assert out["available"] is True
    assert out["summary"]["high"] is None and out["summary"]["low"] is None


def test_a_fresh_chart_is_not_called_stale(bind):
    from ai.departments import assistant_ops

    now = datetime.now(UTC)
    bars = [
        {
            "timestamp": int((now - timedelta(hours=12 - i)).timestamp()),
            "open": 1,
            "high": 2,
            "low": 0.5,
            "close": 1 + i,
        }
        for i in range(12)
    ]
    with bind(FakeCaller("u", {"/api/trading/ohlcv/XAUUSD": (200, bars)})):
        out = assistant_ops.market_chart(operator="u", timeframe="1h")
    assert out["summary"]["stale"] is False and out["summary"]["change_pct"] > 0


# ── the caller ────────────────────────────────────────────────────────────────


def _request(headers=None, cookies=None):
    return SimpleNamespace(
        headers=headers or {}, cookies=cookies or {}, app=object(), client=SimpleNamespace(host="203.0.113.7")
    )


def test_the_caller_takes_the_bearer_token_first():
    from ai.assistant.caller import from_request

    async def go():
        return from_request(_request({"authorization": "Bearer abc"}, {"hopefx_access_token": "cookie"}), "u1")

    caller = asyncio.run(go())
    assert caller.token == "abc" and caller.subject == "u1" and caller.client_host == "203.0.113.7"


def test_the_caller_falls_back_to_the_session_cookie():
    from ai.assistant.caller import from_request

    async def go():
        return from_request(_request(cookies={"hopefx_access_token": "cookie"}), "u1")

    assert asyncio.run(go()).token == "cookie"


def test_no_credential_means_no_tools():
    from ai.assistant.caller import from_request

    async def go():
        return from_request(_request(), "u1")

    assert asyncio.run(go()) is None
    assert from_request(None, "u1") is None


def test_a_caller_built_off_a_loop_is_refused_quietly():
    from ai.assistant.caller import from_request

    # No running loop: binding fails closed (None), it does not raise into chat.
    assert from_request(_request({"authorization": "Bearer abc"}), "u1") is None


def test_the_caller_refuses_without_an_app_and_on_its_own_loop():
    from ai.assistant.caller import UserCaller

    with pytest.raises(RuntimeError, match="no running app"):
        UserCaller(app=None, token="t", subject="u", client_host="", loop=None).get("/x")

    async def on_loop():
        caller = UserCaller(app=object(), token="t", subject="u", client_host="", loop=asyncio.get_running_loop())
        caller.get("/x")

    with pytest.raises(RuntimeError, match="off the event loop"):
        asyncio.run(on_loop())


def test_the_caller_reaches_a_real_asgi_app_with_the_users_token():
    from ai.assistant.caller import UserCaller

    app = FastAPI()

    @app.get("/echo")
    async def echo(request: Request):
        return {"auth": request.headers.get("authorization"), "q": request.query_params.get("q")}

    @app.get("/text")
    async def text():
        from fastapi.responses import PlainTextResponse

        return PlainTextResponse("not json")

    async def go():
        loop = asyncio.get_running_loop()
        caller = UserCaller(app=app, token="tok", subject="u", client_host="198.51.100.1", loop=loop)
        return await asyncio.to_thread(lambda: (caller.get("/echo", {"q": "1"}), caller.get("/text")))

    (status, body), (status2, body2) = asyncio.run(go())
    assert status == 200 and body == {"auth": "Bearer tok", "q": "1"}
    assert status2 == 200 and body2 == "not json"


# ── the watcher's quiet paths ────────────────────────────────────────────────


def test_the_watcher_is_quiet_without_a_bus_and_ignores_old_or_unreadable_entries(monkeypatch):
    from ai.awareness import watchers
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "ai_tool_bus", None, raising=False)
    assert watchers._watch_chat_lookups_refused() is None

    old = (datetime.now(UTC) - timedelta(hours=3)).isoformat()
    entries = (
        [{"at": old, "tool": "assistant.risk_status", "allowed": False, "reason_codes": ["x"]}] * 5
        + [{"at": "not-a-time", "tool": "assistant.risk_status", "allowed": False}] * 5
        + [{"at": datetime.now(UTC).isoformat(), "tool": "research_intelligence.x", "allowed": False}] * 5
        + [{"at": datetime.now(UTC).isoformat(), "tool": "assistant.risk_status", "allowed": True}] * 5
    )
    monkeypatch.setattr(app_state, "ai_tool_bus", SimpleNamespace(audit=lambda: entries), raising=False)
    assert watchers._watch_chat_lookups_refused() is None
