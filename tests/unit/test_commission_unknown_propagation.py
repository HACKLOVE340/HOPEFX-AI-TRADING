from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from execution.position_tracker import Position, PositionTracker
from execution.trade_executor import TradeExecutor


@pytest.mark.unit
@pytest.mark.asyncio
async def test_position_and_aggregate_pnl_are_unmeasured_when_commission_is_unknown() -> None:
    position = Position(
        id="p-unknown-fee",
        symbol="XAUUSD",
        side="long",
        quantity=1.0,
        entry_price=2000.0,
        current_price=2010.0,
        unrealized_pnl=10.0,
        commission=None,
        commission_unconfirmed=True,
    )
    tracker = PositionTracker()
    await tracker.add_position(position)

    pnl = tracker.get_total_pnl()
    assert position.total_pnl is None
    assert pnl["unrealized"] == pytest.approx(10.0)
    assert pnl["commission"] is None
    assert pnl["total"] is None
    assert pnl["commission_unconfirmed"] is True


@pytest.mark.unit
@pytest.mark.asyncio
async def test_close_does_not_double_entry_fee_or_claim_unknown_exit_fee_is_zero() -> None:
    position = Position(
        id="p-close-fee",
        symbol="XAUUSD",
        side="long",
        quantity=1.0,
        entry_price=2000.0,
        current_price=2000.0,
        commission=0.25,
    )
    tracker = PositionTracker()
    await tracker.add_position(position)

    closed = await tracker.close_position("p-close-fee", exit_price=2010.0, commission=None)

    assert closed is position
    assert closed.commission is None
    assert closed.commission_unconfirmed is True
    assert closed.total_pnl is None


@pytest.mark.unit
@pytest.mark.asyncio
async def test_trade_executor_close_result_preserves_unknown_commission() -> None:
    position = Position(
        id="p-exec-close-fee",
        symbol="XAUUSD",
        side="long",
        quantity=1.0,
        entry_price=2000.0,
        current_price=2010.0,
        commission=0.25,
    )
    tracker = PositionTracker()
    await tracker.add_position(position)

    async def close_position(position_id: str) -> bool:
        return position_id == "p-exec-close-fee"

    broker = SimpleNamespace(close_position=AsyncMock(side_effect=close_position))
    risk = SimpleNamespace(
        current_balance=10_000.0,
        current_drawdown=0.0,
        _trading_halted=False,
        _halt_reason="",
        notify_position_closed=lambda _symbol: None,
        update_equity=lambda _value: None,
        record_trade_outcome=lambda **_kwargs: None,
    )
    executor = TradeExecutor(broker=broker, risk_manager=risk, position_tracker=tracker)

    result = await executor._execute_close({"position_id": "p-exec-close-fee"})

    assert result.success is True
    assert result.commission is None
    assert result.filled_quantity == pytest.approx(1.0)
    assert tracker.get_position("p-exec-close-fee") is None
