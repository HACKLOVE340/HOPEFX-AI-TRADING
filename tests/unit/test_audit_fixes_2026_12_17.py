# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Regression tests for the 2026-12-17 ecosystem audit batch (F-02..F-15)."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

pytestmark = pytest.mark.unit


# ── F-02: UnifiedGateway external dispatch uses valid ModelRequest ────────────


def test_unified_gateway_external_calls_use_valid_model_request() -> None:
    from ai.gateway.client import ModelRequest
    from ai.gateway.unified import UnifiedGateway

    seen: list[tuple[str, ModelRequest, str]] = []

    class _FakeClient:
        def call_sync(self, request: ModelRequest, *, operator: str) -> Any:
            seen.append(("call", request, operator))
            return SimpleNamespace(text="hello", model="claude-opus-5")

        def stream_sync(self, request: ModelRequest, *, operator: str):
            seen.append(("stream", request, operator))
            yield "he"
            yield "llo"

    gw = UnifiedGateway()
    gw._gateway_client = _FakeClient()

    out = gw._generate_external("anthropic", "ping", 128, 0.2)
    assert out == {"text": "hello", "model_id": "claude-opus-5", "version": "api"}

    chunks = list(gw._stream_external("ollama", "ping", 64, 0.1))
    assert chunks == ["he", "llo"]

    assert len(seen) == 2
    assert seen[0][1].role == "reasoning"
    assert seen[0][1].require_durable_audit is False
    assert seen[0][2] == "unified_gateway"
    assert seen[1][1].role == "fast"
    assert seen[1][1].require_durable_audit is False


def test_unified_gateway_does_not_swallow_type_error() -> None:
    from ai.gateway.unified import UnifiedGateway

    class _BrokenClient:
        def call_sync(self, *_a: Any, **_kw: Any) -> Any:
            raise TypeError("unexpected keyword")

    gw = UnifiedGateway()
    gw._gateway_client = _BrokenClient()
    with pytest.raises(TypeError, match="unexpected keyword"):
        gw._generate_external("anthropic", "ping", 64, 0.2)


# ── F-03: runner_wiring_from_env unified on AI_JOB_RUNNER_URL + commit ────────


def test_runner_wiring_from_env_requires_url_secret_and_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai.job_runner_client import runner_wiring_from_env

    for key in ("AI_JOB_RUNNER_URL", "AI_JOB_RUNNER_BASE_URL", "AI_JOB_RUNNER_SECRET", "AI_JOB_RUNNER_EXPECTED_COMMIT"):
        monkeypatch.delenv(key, raising=False)

    # Legacy AI_JOB_RUNNER_BASE_URL alone does not wire the runner.
    monkeypatch.setenv("AI_JOB_RUNNER_BASE_URL", "http://runner:9000")
    monkeypatch.setenv("AI_JOB_RUNNER_SECRET", "s3cr3t")
    monkeypatch.setenv("AI_JOB_RUNNER_EXPECTED_COMMIT", "a" * 40)
    url, secret, remedy = runner_wiring_from_env()
    assert (url, secret) == ("", "")
    assert "AI_JOB_RUNNER_URL" in remedy

    # Missing/invalid expected commit refuses.
    monkeypatch.setenv("AI_JOB_RUNNER_URL", "http://runner:9000")
    monkeypatch.setenv("AI_JOB_RUNNER_EXPECTED_COMMIT", "not-a-sha")
    url, secret, remedy = runner_wiring_from_env()
    assert (url, secret) == ("", "")
    assert "AI_JOB_RUNNER_EXPECTED_COMMIT" in remedy

    # All three valid -> configured.
    monkeypatch.setenv("AI_JOB_RUNNER_EXPECTED_COMMIT", "a" * 40)
    url, secret, remedy = runner_wiring_from_env()
    assert (url, secret, remedy) == ("http://runner:9000", "s3cr3t", "")


# ── F-04: unwired mobile & copy-trading engines fail closed without gate ──────


def test_mobile_trading_engine_refuses_without_pre_trade_gate() -> None:
    from mobile.trading import MobileTradingEngine

    broker = SimpleNamespace(place_order=AsyncMock())
    engine = MobileTradingEngine(broker=broker)
    res = asyncio.run(engine.place_order_async("u1", "XAUUSD", "BUY", 0.1))
    assert res["status"] == "rejected"
    assert res["order_id"] is None
    broker.place_order.assert_not_awaited()


def test_mobile_trading_engine_does_not_fabricate_order_id() -> None:
    from mobile.trading import MobileTradingEngine

    broker = SimpleNamespace(place_order=AsyncMock(return_value={"status": "submitted"}))
    gate = MagicMock()
    engine = MobileTradingEngine(broker=broker, pre_trade_gate=gate)
    res = asyncio.run(engine.place_order_async("u1", "XAUUSD", "BUY", 0.1))
    assert res["order_id"] is None
    assert res["status"] == "submitted"
    gate.check.assert_called_once()


def test_copy_trading_engine_refuses_without_pre_trade_gate_and_reports_submitted() -> None:
    from decimal import Decimal

    from social.copy_trading import CopyTradingEngine

    broker = SimpleNamespace(place_order=MagicMock(return_value={"id": "ord-1"}))
    eng_ungated = CopyTradingEngine(broker=broker)
    eng_ungated.start_copying("f1", "l1", copy_ratio=1.0, max_allocation=Decimal("1000"))
    res = eng_ungated.broadcast_trade("l1", "XAUUSD", "BUY", 1.0, 2600.0, "fill-1")
    assert res["f1"]["status"] == "rejected"
    broker.place_order.assert_not_called()

    gate = MagicMock()
    eng_gated = CopyTradingEngine(broker=broker, pre_trade_gate=gate)
    eng_gated.start_copying("f1", "l1", copy_ratio=1.0, max_allocation=Decimal("1000"))
    res_ok = eng_gated.broadcast_trade("l1", "XAUUSD", "BUY", 1.0, 2600.0, "fill-1")
    assert res_ok["f1"]["status"] == "submitted"
    gate.check.assert_called_once()


def test_advanced_copy_trading_engine_refuses_without_pre_trade_gate() -> None:
    from social.copy_trading_engine import (
        AdvancedCopyTradingEngine,
        FollowerConfig,
        SignalMessage,
        TradeAllocationStrategy,
    )

    broker = SimpleNamespace(place_order=MagicMock())
    engine = AdvancedCopyTradingEngine(broker=broker)
    engine.register_trader("leader1", "l@example.com", 10_000.0)
    follower = FollowerConfig(
        follower_id="f1",
        trader_id="leader1",
        allocation_strategy=next(iter(TradeAllocationStrategy)),
        account_balance=5_000.0,
    )
    signal = SignalMessage(
        signal_id="sig-1",
        trader_id="leader1",
        symbol="XAUUSD",
        side="BUY",
        entry_price=2600.0,
        stop_loss=2590.0,
        take_profit=2620.0,
        lot_size=0.1,
        risk_amount=100.0,
        reason="test",
    )
    res = engine.broadcast_signal(signal, [follower])
    assert res["f1"]["status"] == "rejected"
    assert res["f1"]["reason"] == "pre_trade_gate_not_injected"
    broker.place_order.assert_not_called()


# ── F-08: UserCaller JSON cap & MCP timeout + output cap ──────────────────────


def test_user_caller_caps_oversized_json_response(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai.assistant import caller as caller_mod

    monkeypatch.setattr(caller_mod, "MAX_RESPONSE_CHARS", 120)

    class _FakeResp:
        status_code = 200
        text = ""

        def json(self) -> Any:
            return {"data": "x" * 500}

    class _FakeAsyncClient:
        def __init__(self, **_kw: Any) -> None:
            pass

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *_a: Any) -> None:
            return None

        async def get(self, *_a: Any, **_kw: Any) -> _FakeResp:
            return _FakeResp()

    import httpx

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)
    uc = caller_mod.UserCaller(app=object(), token="tok", subject="u1", client_host="127.0.0.1", loop=None)
    status_code, body = asyncio.run(uc._aget("/api/test", None))
    assert status_code == 200
    assert body["_truncated"] is True
    assert len(body["preview"]) == 120


def test_mcp_readonly_caps_output_and_enforces_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai.departments import DepartmentAction
    from ai.tools import mcp_readonly
    from core.ai_tool_permissions import ToolRisk

    monkeypatch.setattr(mcp_readonly, "MAX_RESULT_CHARS", 100)

    class _BigBus:
        def invoke(self, name: str, *, operator: str, **_kw: Any) -> Any:
            return SimpleNamespace(value={"blob": "a" * 400})

    tools = {"big": DepartmentAction(name="big", risk=ToolRisk.READ_ONLY, summary="test tool", handler=lambda: None)}
    resp = mcp_readonly.handle_message(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "big", "arguments": {}}},
        bus=_BigBus(),
        tools=tools,
        operator="op",
    )
    assert resp is not None
    assert resp["result"]["isError"] is False
    assert "truncated" in resp["result"]["content"][0]["text"]

    class _SlowBus:
        def invoke(self, name: str, *, operator: str, **_kw: Any) -> Any:
            time.sleep(0.5)
            return SimpleNamespace(value="late")

    resp_to = mcp_readonly.handle_message(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "big", "arguments": {}}},
        bus=_SlowBus(),
        tools=tools,
        operator="op",
        timeout_s=0.05,
    )
    assert resp_to is not None
    assert resp_to["result"]["isError"] is True
    assert "timed out" in resp_to["result"]["content"][0]["text"]


# ── F-13: canonical sorted-key JSON for prompt-cache-capable adapters ─────────


def test_anthropic_adapter_serializes_canonical_sorted_json() -> None:
    from ai.gateway.adapters import AnthropicAdapter, OpenAIAdapter

    ant = AnthropicAdapter()
    kw1 = ant._request_body_kwargs({"x-api-key": "k"}, {"b": 1, "a": {"z": 2, "m": 3}})
    kw2 = ant._request_body_kwargs({"x-api-key": "k"}, {"a": {"m": 3, "z": 2}, "b": 1})
    assert "content" in kw1 and "json" not in kw1
    assert kw1["content"] == kw2["content"] == b'{"a":{"m":3,"z":2},"b":1}'
    assert kw1["headers"]["content-type"] == "application/json"

    oai = OpenAIAdapter()
    kw_oai = oai._request_body_kwargs({"authorization": "Bearer k"}, {"b": 1, "a": 2})
    assert "json" in kw_oai


# ── F-15: OMS client_order_id uses full 128-bit 32-hex UUID ───────────────────


def test_oms_order_client_order_id_is_32_hex_chars() -> None:
    from execution.oms import Order

    o1, o2 = Order(), Order()
    assert len(o1.client_order_id) == 32
    assert all(c in "0123456789abcdef" for c in o1.client_order_id)
    assert o1.client_order_id != o2.client_order_id


def test_user_caller_requests_cancellation_when_worker_wait_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    import concurrent.futures

    from ai.assistant import caller

    class _TimedOutFuture:
        cancelled = False

        def result(self, *, timeout: float) -> Any:
            assert timeout == caller.REQUEST_TIMEOUT_S + 5.0
            raise concurrent.futures.TimeoutError()

        def cancel(self) -> bool:
            self.cancelled = True
            return True

    future = _TimedOutFuture()
    loop = object()

    def schedule(coro: Any, target_loop: Any) -> _TimedOutFuture:
        assert target_loop is loop
        coro.close()
        return future

    monkeypatch.setattr(asyncio, "run_coroutine_threadsafe", schedule)
    user = caller.UserCaller(app=object(), token="tok", subject="u1", client_host="127.0.0.1", loop=loop)
    with pytest.raises(concurrent.futures.TimeoutError):
        user.get("/api/test")
    assert future.cancelled is True
