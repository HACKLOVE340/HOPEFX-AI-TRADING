"""A broker acknowledgement is not evidence that a market order filled."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from api import trading
from brokers.base import MarketOrderResult, Order, OrderSide, OrderStatus, OrderType
from core.metrics import ORDERS_TOTAL
from research.pipeline import paper_trading_gate
from tests.unit.test_trading_route_safety_parity import legacy as legacy


@pytest.fixture
def effects(monkeypatch, tmp_path):
    messages = []

    async def send_to_user(user_id, channel, message):
        messages.append((user_id, channel, message))

    from api import ws_live

    monkeypatch.setattr(ws_live, "get_live_manager", lambda: SimpleNamespace(send_to_user=send_to_user))
    monkeypatch.setattr(trading, "_send_fill_push", lambda *args: None)
    monkeypatch.setattr(trading, "_send_fill_email", lambda *args: None)
    monkeypatch.setenv("PAPER_FILL_COUNT", "0")
    monkeypatch.setenv("OANDA_PAPER_FILL_COUNT", "0")
    gate = paper_trading_gate.PaperTradingGate(state_path=str(tmp_path / "gate.json"))
    monkeypatch.setattr(paper_trading_gate, "get_gate", lambda: gate)
    metric = ORDERS_TOTAL.labels(symbol="XAUUSD", side="buy", status="filled")
    return messages, gate, metric, metric._value.get()


def request():
    return trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=2)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["pending", "open", "accepted"])
async def test_pending_dicts_do_not_create_fills(effects, status):
    messages, gate, metric, before = effects
    result = await trading._record_fill(request(), {"order_id": "pending-1", "status": status, "quantity": 2}, "alice")
    assert result["status"] == status
    assert result["filled_quantity"] == 0
    assert result["filled_price"] is None
    assert messages == []
    assert gate.fill_count == 0
    assert metric._value.get() == before


@pytest.mark.asyncio
async def test_pending_real_order_does_not_create_fill(effects):
    messages, gate, metric, before = effects
    acknowledgement = Order("pending-2", "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)
    result = await trading._record_fill(request(), acknowledgement, "alice")
    assert result["status"] == "pending"
    assert result["filled_quantity"] == 0
    assert result["filled_price"] is None
    assert messages == []
    assert gate.fill_count == 0
    assert metric._value.get() == before


@pytest.mark.asyncio
async def test_pending_without_an_identifier_is_uncertain(effects):
    messages, gate, metric, before = effects
    result = await trading._record_fill(request(), {"status": "pending"}, "alice")
    assert result["status"] == "uncertain"
    assert result["filled_quantity"] is None
    assert "reconcile" in result["reason"]
    assert messages == []
    assert gate.fill_count == 0
    assert metric._value.get() == before


@pytest.mark.asyncio
@pytest.mark.parametrize("dict_result", [False, True])
async def test_partial_fill_reports_only_executed_quantity(effects, dict_result):
    messages, gate, metric, before = effects

    partial_before = ORDERS_TOTAL.labels(symbol="XAUUSD", side="buy", status="partial")._value.get()
    acknowledgement = (
        {"order_id": "partial-1", "status": "partial", "filled_quantity": 0.5, "fill_price": 2000}
        if dict_result
        else Order(
            "partial-1",
            "XAUUSD",
            OrderSide.BUY,
            OrderType.MARKET,
            2,
            status=OrderStatus.PARTIAL,
            filled_quantity=0.5,
            average_price=2000,
        )
    )
    result = await trading._record_fill(request(), acknowledgement, "alice")
    assert result["status"] == "partial"
    assert result["filled_quantity"] == 0.5
    assert result["filled_price"] == 2000
    assert messages[0][2]["data"]["quantity"] == 0.5
    assert messages[0][2]["data"]["price"] == 2000
    assert gate.fill_count == 1
    # A partial fill is counted under status="partial" since 97108ffcf (metrics
    # distinguish partial from full fills); it must NOT count as "filled".
    assert metric._value.get() == before

    partial = ORDERS_TOTAL.labels(symbol="XAUUSD", side="buy", status="partial")
    assert partial._value.get() == partial_before + 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "quantity,price,status",
    [
        (None, 2000, "filled"),
        (0, 2000, "filled"),
        (float("nan"), 2000, "filled"),
        (float("inf"), 2000, "filled"),
        (1, float("nan"), "filled"),
        (1, float("inf"), "filled"),
        (1, 0, "filled"),
        (1, None, "filled"),
        (1, "bad", "filled"),
        (1, 2000, "unknown"),
        (3, 2000, "filled"),
    ],
)
async def test_unverified_fill_never_creates_counter_or_notification(effects, quantity, price, status):
    messages, gate, metric, before = effects
    result = await trading._record_fill(
        request(),
        {
            "order_id": "uncertain-1",
            "status": status,
            "filled_quantity": quantity,
            "fill_price": price,
            "quantity": 2,
        },
        "alice",
    )
    assert result["status"] == "uncertain"
    assert result["filled_quantity"] is None
    assert result["filled_price"] is None
    assert messages == []
    assert gate.fill_count == 0
    assert metric._value.get() == before


def test_legacy_http_keeps_pending_status(legacy, effects, monkeypatch):
    client, _, _ = legacy
    messages, gate, metric, before = effects
    monkeypatch.setattr(trading, "_get_kill_switch", lambda: SimpleNamespace(is_active=lambda: False))

    async def submit(order, user_id, **_kwargs):  # the route now also passes client_order_id
        return {"order_id": "pending-http", "status": "accepted"}

    monkeypatch.setattr(trading, "_route_to_broker", submit)
    response = client.post("/api/v1/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 0.1})
    assert response.status_code == 201
    assert response.json()["status"] == "accepted"
    assert response.json()["filled_quantity"] == 0
    assert response.json()["average_price"] is None
    assert messages == []
    assert gate.fill_count == 0
    assert metric._value.get() == before


@pytest.mark.asyncio
async def test_normalized_full_fill_keeps_actual_order_identifier(effects):
    messages, gate, metric, before = effects
    result = await trading._record_fill(request(), MarketOrderResult("venue-42", 2000, 2, "filled"), "alice")
    assert result["status"] == "success"
    assert result["order_id"] == "venue-42"
    assert result["filled_quantity"] == 2
    assert messages[0][2]["data"]["trade_id"] == "venue-42"
    assert gate.fill_count == 1
    assert metric._value.get() == before + 1


def test_uncertain_http_response_is_an_outcome_unknown_502(legacy, effects, monkeypatch):
    """Changed 2026-11-25: an unverified fill used to be a 201 with ``status: "uncertain"``,
    stored as a completed Idempotency-Key. It is now a 502 that names the client order id
    to reconcile, and the key stays reserved as UNKNOWN. Still: no fill is announced."""
    client, _, _ = legacy
    messages, gate, metric, before = effects
    monkeypatch.setattr(trading, "_get_kill_switch", lambda: SimpleNamespace(is_active=lambda: False))
    client.app.include_router(trading.router)

    async def submit(order, user_id, **_kwargs):
        return {"order_id": "uncertain-http", "status": "filled", "quantity": order.quantity}

    monkeypatch.setattr(trading, "_route_to_broker", submit)
    for path in ("/api/v1/orders", "/api/trading/orders"):
        response = client.post(path, json={"symbol": "XAUUSD", "side": "buy", "quantity": 0.1})
        assert response.status_code == 502, response.text
        detail = str(response.json().get("detail", "")).lower()
        assert "unknown" in detail
        assert "reconcile" in detail and "client order id hopefx-" in detail
    assert messages == []
    assert gate.fill_count == 0
    assert metric._value.get() == before
