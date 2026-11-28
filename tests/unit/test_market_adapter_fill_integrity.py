"""Adapter normalization cannot promote requested values into fill evidence."""

from types import SimpleNamespace

import pytest

from brokers.base import MarketOrderResult
from tests.unit.test_market_acknowledgement_truth import effects as effects, request


@pytest.mark.parametrize("status", ["filled", "partial"])
def test_requested_values_are_not_fill_measurements(status):
    native = SimpleNamespace(id="native-1", status=status, quantity=2, price=2000)
    result = MarketOrderResult.from_order(native)
    assert result.status == "uncertain"
    assert result.filled_quantity is None
    assert result.average_fill_price is None
    assert result.raw is native


@pytest.mark.parametrize("bad", ["bad", float("nan"), float("inf"), True])
def test_malformed_measurements_are_unavailable(bad):
    result = MarketOrderResult.from_order(
        SimpleNamespace(id="native-1", status="filled", filled_quantity=bad, average_price=bad)
    )
    assert result.status == "uncertain"
    assert result.filled_quantity is None
    assert result.average_fill_price is None


@pytest.mark.parametrize("shape", [dict, SimpleNamespace])
def test_explicit_partial_measurements_are_preserved(shape):
    result = MarketOrderResult.from_order(
        shape(
            id="native-1",
            status="partial",
            quantity=2,
            price=2100,
            filled_quantity="0.5",
            average_price="2000",
        )
    )
    assert result.status == "partial"
    assert result.filled_quantity == pytest.approx(0.5, abs=1e-9)
    assert result.average_fill_price == pytest.approx(2000, abs=0.01)


@pytest.mark.asyncio
async def test_adapter_cannot_create_phantom_api_fill(effects):
    from api import trading

    messages, gate, metric, before = effects
    native = SimpleNamespace(id="native-1", status="filled", quantity=2, price=2000)
    result = await trading._record_fill(request(), MarketOrderResult.from_order(native), "alice")
    assert result["status"] == "uncertain"
    assert result["filled_quantity"] is None
    assert messages == []
    assert gate.fill_count == 0
    assert metric._value.get() == before


@pytest.mark.asyncio
async def test_uncertain_adapter_ack_keeps_executor_intent_without_position(monkeypatch):
    from unittest.mock import AsyncMock, patch

    from tests.unit.test_trade_executor_comprehensive import _make_executor, _signal

    executor = _make_executor()
    executor.broker.place_market_order = AsyncMock(
        return_value=MarketOrderResult.from_order(
            SimpleNamespace(id="native-1", status="filled", quantity=1, price=2000)
        )
    )
    executor._journal_intent = AsyncMock()
    executor._clear_intent = AsyncMock()
    # This test isolates the post-submission acknowledgement boundary. Existing
    # executor tests cover its independent pre-submission gate; no broker runs.
    with patch("risk.pre_trade_gate.PreTradeGate"):
        result = await executor._execute_open(_signal(price=2000))
    assert result.success is False
    assert result.status.value == "uncertain"
    assert result.filled_quantity is None
    executor._journal_intent.assert_awaited_once()
    executor._clear_intent.assert_not_awaited()
    executor.position_tracker.add_position.assert_not_awaited()
    executor.risk_manager.notify_position_opened.assert_not_called()


def test_confirmed_quantity_without_price_preserves_known_exposure():
    result = MarketOrderResult.from_order(
        SimpleNamespace(id="native-1", status="filled", filled_quantity=0.5, price=2000)
    )
    assert result.status == "filled"
    assert result.filled_quantity == pytest.approx(0.5, abs=1e-9)
    assert result.average_fill_price is None


@pytest.mark.asyncio
@pytest.mark.parametrize("quantity,order_id", [(0, "native-1"), (float("nan"), "native-1"), (1, "")])
async def test_executor_retains_intent_for_unmeasured_or_unidentified_fill(quantity, order_id):
    from unittest.mock import AsyncMock, patch
    from tests.unit.test_trade_executor_comprehensive import _make_executor, _signal

    executor = _make_executor()
    executor.broker.place_market_order = AsyncMock(return_value=MarketOrderResult(order_id, 2000, quantity, "filled"))
    executor._journal_intent = AsyncMock()
    executor._clear_intent = AsyncMock()
    with patch("risk.pre_trade_gate.PreTradeGate"):
        result = await executor._execute_open(_signal(price=2000))
    assert result.success is False
    assert result.status.value == "uncertain"
    executor._clear_intent.assert_not_awaited()
    executor.position_tracker.add_position.assert_not_awaited()
    executor.risk_manager.notify_position_opened.assert_not_called()


@pytest.mark.asyncio
async def test_executor_tracks_measured_exposure_with_unconfirmed_price():
    from unittest.mock import AsyncMock, patch
    from tests.unit.test_trade_executor_comprehensive import _make_executor, _signal

    executor = _make_executor()
    executor.broker.place_market_order = AsyncMock(
        return_value=MarketOrderResult.from_order(
            SimpleNamespace(id="native-1", status="filled", filled_quantity=0.5, price=9999)
        )
    )
    executor._journal_intent = AsyncMock()
    executor._clear_intent = AsyncMock()
    with patch("risk.pre_trade_gate.PreTradeGate"):
        result = await executor._execute_open(_signal(price=2000))
    assert result.success is True
    position = executor.position_tracker.add_position.await_args.args[0]
    assert position.quantity == pytest.approx(0.5, abs=1e-9)
    # Owner policy 2026-11-20: no provisional price (this asserted the 2000
    # reference before). The exposure is measured; the price is explicitly unknown.
    assert position.entry_price is None
    assert position.price_unknown is True
    assert position.price_unconfirmed is True
    executor._clear_intent.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["partially_filled", "partial_fill"])
@pytest.mark.parametrize("normalize", [False, True])
async def test_partial_status_alias_tracks_measured_exposure(status, normalize):
    from unittest.mock import AsyncMock, patch
    from tests.unit.test_trade_executor_comprehensive import _make_executor, _signal

    native = SimpleNamespace(
        id="native-partial",
        status=status,
        filled_quantity=0.5,
        average_fill_price=2000,
        commission=0,
    )
    acknowledgement = MarketOrderResult.from_order(native) if normalize else native
    executor = _make_executor()
    executor.broker.place_market_order = AsyncMock(return_value=acknowledgement)
    executor._journal_intent = AsyncMock()
    executor._clear_intent = AsyncMock()
    with patch("risk.pre_trade_gate.PreTradeGate"):
        result = await executor._execute_open(_signal(price=2000))
    assert result.success is True
    assert result.status.value == "partial"
    assert result.filled_quantity == pytest.approx(0.5, abs=1e-9)
    position = executor.position_tracker.add_position.await_args.args[0]
    assert position.id == "native-partial"
    assert position.quantity == pytest.approx(0.5, abs=1e-9)
    executor._clear_intent.assert_awaited_once()
    executor.risk_manager.notify_position_opened.assert_called_once()


@pytest.mark.parametrize("status", ["partially_filled", "partial_fill"])
def test_partial_status_alias_without_measurements_stays_uncertain(status):
    result = MarketOrderResult.from_order(SimpleNamespace(id="native-partial", status=status, quantity=2, price=2000))
    assert result.status == "uncertain"
    assert result.filled_quantity is None
