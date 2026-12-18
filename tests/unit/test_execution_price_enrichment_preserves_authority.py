"""Adding a price must not silently erase an order's authorization context."""

import dataclasses
import sys
import time
import types
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from execution.engine import ExecutionEngine, ExecutionRequest, ExecutionStatus


def _request():
    return ExecutionRequest(
        symbol="XAUUSD",
        side="BUY",
        quantity=1,
        decision_id="decision-fixture",
        approval_token="token-fixture",
        account_id="account-a",
        metadata={"caller": "test"},
    )


def _assert_preserved(original, enriched):
    assert enriched is not original and enriched.price == 2000.0
    for item in dataclasses.fields(ExecutionRequest):
        if item.name not in {"price", "metadata"}:
            assert getattr(enriched, item.name) == getattr(original, item.name), item.name
    assert original.price is None and original.metadata == {"caller": "test"}
    assert enriched.metadata is not original.metadata and enriched.metadata["caller"] == "test"


def test_clone_preserves_all_non_enrichment_fields():
    request = _request()
    _assert_preserved(request, ExecutionEngine._clone_request_with_price(request, 2000.0, {"source": "test"}))


def test_tick_feed_enrichment_preserves_authority(monkeypatch):
    import risk.lookahead_guard as guard

    monkeypatch.setattr(guard, "live_guard", guard.LiveTradingGuard(strict=True))
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._last_ticks = {"XAUUSD": SimpleNamespace(timestamp=datetime.now(timezone.utc), mid=2000.0, source="test")}
    request = _request()
    _assert_preserved(request, engine._enrich_price_from_tick_feed(request))


@pytest.mark.asyncio
async def test_data_layer_enrichment_preserves_authority(monkeypatch):
    tick = SimpleNamespace(mid=2000.0, source="test", confidence=1.0)
    orchestrator = SimpleNamespace(is_safe_to_trade=lambda: True, get_latest_tick=lambda _symbol: tick)
    module = types.ModuleType("data_layer.orchestrator")
    module.orchestrator = orchestrator
    monkeypatch.setitem(sys.modules, "data_layer.orchestrator", module)
    engine = ExecutionEngine.__new__(ExecutionEngine)
    request = _request()
    _assert_preserved(request, await engine._enrich_price_from_data_layer(request, time.monotonic()))


def test_account_binding_still_checked_after_price_enrichment(monkeypatch):
    monkeypatch.setenv("EXECUTION_REQUIRE_RISK_DECISION", "1")
    module = types.ModuleType("finance.risk_decision")
    module.risk_decision_service = SimpleNamespace(
        get_decision=lambda _id: {
            "decision": "approved",
            "symbol": "XAUUSD",
            "side": "BUY",
            "quantity": 1,
            "account_id": "account-b",
        },
        is_decision_valid=lambda _id: True,
    )
    monkeypatch.setitem(sys.modules, "finance.risk_decision", module)
    engine = ExecutionEngine.__new__(ExecutionEngine)
    enriched = engine._clone_request_with_price(_request(), 2000.0, {})
    report = engine._require_durable_authorisation(enriched, time.monotonic())
    assert report is not None and report.status is ExecutionStatus.BLOCKED
    assert "another account" in report.message
