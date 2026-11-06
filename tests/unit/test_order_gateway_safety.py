from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from execution.order_gateway import OrderGateway
from execution.trade_executor import ExecutionResult, OrderStatus


@pytest.fixture
def successful_executor() -> AsyncMock:
    executor = AsyncMock()
    executor.execute_signal.return_value = ExecutionResult(
        success=True,
        order_id="order-1",
        filled_quantity=1.0,
        average_price=2000.0,
        commission=0.5,
        status=OrderStatus.FILLED,
        message="filled",
    )
    return executor


@pytest.mark.asyncio
async def test_sync_send_order_fails_fast_inside_running_event_loop(successful_executor: AsyncMock) -> None:
    gateway = OrderGateway(executor=successful_executor)
    order = gateway.create_order("order-1", 1.0, 2000.0, 0.5)

    with pytest.raises(RuntimeError, match="await send_order_async"):
        gateway.send_order(order)

    successful_executor.execute_signal.assert_not_awaited()


@pytest.mark.asyncio
async def test_async_send_order_routes_without_blocking(successful_executor: AsyncMock) -> None:
    gateway = OrderGateway(executor=successful_executor)
    order = gateway.create_order("order-1", 1.0, 2000.0, 0.5)

    result = await gateway.send_order_async(order)

    assert result.success is True
    assert order.is_filled is True
    successful_executor.execute_signal.assert_awaited_once()


@pytest.mark.asyncio
async def test_async_send_order_rejects_success_without_fill() -> None:
    executor = AsyncMock()
    executor.execute_signal.return_value = ExecutionResult(
        success=True,
        order_id="order-1",
        filled_quantity=None,
        average_price=2000.0,
        commission=None,
        status=OrderStatus.FILLED,
        message="filled",
    )
    gateway = OrderGateway(executor=executor)
    order = gateway.create_order("order-1", 1.0, 2000.0, 0.5)

    result = await gateway.send_order_async(order)

    assert result.success is False
    assert result.status is OrderStatus.ERROR
    assert result.filled_quantity == 0.0
    assert order.is_rejected is True
    assert "no filled quantity" in (order.rejection_reason or "")


def test_sync_send_order_rejects_success_without_fill() -> None:
    executor = AsyncMock()
    executor.execute_signal.return_value = ExecutionResult(
        success=True,
        order_id="order-1",
        filled_quantity=None,
        average_price=2000.0,
        commission=None,
        status=OrderStatus.FILLED,
        message="filled",
    )
    gateway = OrderGateway(executor=executor)
    order = gateway.create_order("order-1", 1.0, 2000.0, 0.5)

    result = gateway.send_order(order)

    assert result.success is False
    assert result.status is OrderStatus.ERROR
    assert result.filled_quantity == 0.0
    assert order.is_rejected is True
    assert "no filled quantity" in (order.rejection_reason or "")


def test_order_rejects_invalid_numeric_inputs() -> None:
    with pytest.raises(ValueError, match="finite and non-zero"):
        OrderGateway().create_order("zero", 0.0, 2000.0, 0.5)
    with pytest.raises(ValueError, match="finite and non-negative"):
        OrderGateway().create_order("price", 1.0, -1.0, 0.5)
    with pytest.raises(ValueError, match="finite and non-negative"):
        OrderGateway().create_order("commission", 1.0, 2000.0, -0.1)


def test_order_rejects_non_positive_or_oversized_fills() -> None:
    order = OrderGateway().create_order("fill", -1.0, 2000.0, 0.5)
    with pytest.raises(ValueError, match="positive"):
        order.fill(0.0)
    with pytest.raises(ValueError, match="cannot exceed"):
        order.fill(1.1)
