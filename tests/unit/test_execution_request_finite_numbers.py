"""Execution requests must reject invalid quantities and order prices."""

from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

import execution.engine as module
from execution.engine import ExecutionEngine, ExecutionRequest, ExecutionStatus


@pytest.mark.parametrize("quantity", [float("nan"), float("inf"), float("-inf"), True, False, "1", None])
def test_constructor_rejects_nonfinite_and_non_numeric_quantities(quantity):
    with pytest.raises(ValueError, match="quantity"):
        ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=quantity)


@pytest.mark.parametrize("field,order_type", [("price", "LIMIT"), ("stop_price", "STOP"), ("price", "MARKET")])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), True, "2000", 0, -1])
def test_constructor_rejects_invalid_supplied_prices(field, order_type, value):
    with pytest.raises(ValueError, match=field):
        ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1, order_type=order_type, **{field: value})


def test_constructor_accepts_finite_decimal_quantity_and_prices():
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=Decimal("0.1"), price=Decimal("2000.0"))
    assert request.quantity == Decimal("0.1") and request.price == Decimal("2000.0")


@pytest.mark.asyncio
@pytest.mark.parametrize("field,bad", [("quantity", float("nan")), ("quantity", "bad"), ("price", float("inf"))])
async def test_execute_refuses_mutated_request_before_enrichment_or_gates(monkeypatch, field, bad):
    monkeypatch.delenv("EXECUTION_REQUIRE_RISK_DECISION", raising=False)
    monkeypatch.setattr(module, "_get_module_tracer", lambda: None)
    engine = ExecutionEngine.__new__(ExecutionEngine)
    engine._inc_orders = AsyncMock()
    engine._inc_blocks = AsyncMock()
    engine._enrich_price_from_data_layer = AsyncMock(side_effect=AssertionError("must not reach enrichment"))
    request = ExecutionRequest(symbol="XAUUSD", side="BUY", quantity=1)
    setattr(request, field, bad)
    report = await engine.execute(request)
    assert report.status is ExecutionStatus.BLOCKED and "INVALID_REQUEST" in report.message
    engine._enrich_price_from_data_layer.assert_not_awaited()
    engine._inc_blocks.assert_awaited_once()
