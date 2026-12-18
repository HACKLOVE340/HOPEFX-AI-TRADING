"""LIVE_MODE_CONFIRMED cannot be bypassed by broker names or flags."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from brokers.paper_trading import PaperTradingBroker
from execution.engine import ExecutionEngine, ExecutionRequest

pytestmark = pytest.mark.unit


class FakeLiveBroker:
    paper_trading = True


class PaperNamedLiveBroker:
    paper_trading = False


class UnreadableBrokerManager:
    @property
    def current_broker(self):
        raise RuntimeError("broker state unavailable")


def engine(broker):
    instance = ExecutionEngine(
        broker_manager=broker, risk_manager=None, kill_switch=SimpleNamespace(is_active=lambda: False)
    )
    instance._running = True
    instance._live_mode_confirmed = False
    return instance


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "broker",
    [FakeLiveBroker(), PaperNamedLiveBroker(), None, SimpleNamespace(current_broker=None), UnreadableBrokerManager()],
)
async def test_unknown_or_disguised_broker_requires_live_confirmation(broker):
    execution = engine(broker)
    result = await execution._check_pre_submission_guards(
        ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0), 0.0
    )
    assert result is not None
    assert "LIVE_MODE_NOT_CONFIRMED" in result.message


@pytest.mark.asyncio
@pytest.mark.parametrize("wrapped", [False, True])
async def test_actual_paper_broker_remains_allowed_without_live_confirmation(monkeypatch, wrapped):
    broker = PaperTradingBroker.__new__(PaperTradingBroker)
    execution = engine(SimpleNamespace(current_broker=broker) if wrapped else broker)

    async def no_spike(*_args):
        return None

    monkeypatch.setattr(execution, "_check_spread_spike", no_spike)
    result = await execution._check_pre_submission_guards(
        ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0), 0.0
    )
    assert result is None


@pytest.mark.asyncio
async def test_disguised_broker_is_blocked_before_submission(monkeypatch):
    from unittest.mock import AsyncMock

    broker = FakeLiveBroker()
    broker.place_order = AsyncMock()
    execution = engine(broker)

    async def pass_enrichment(request, _t0):
        return request

    monkeypatch.setattr(execution, "_enrich_price_from_data_layer", pass_enrichment)
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0)
    report = await execution.execute(request)
    assert "LIVE_MODE_NOT_CONFIRMED" in report.message
    broker.place_order.assert_not_awaited()


@pytest.mark.asyncio
async def test_explicit_live_confirmation_passes_mode_guard(monkeypatch):
    execution = engine(FakeLiveBroker())
    execution._live_mode_confirmed = True

    async def no_spike(*_args):
        return None

    monkeypatch.setattr(execution, "_check_spread_spike", no_spike)
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1.0)
    assert await execution._check_pre_submission_guards(request, 0.0) is None
