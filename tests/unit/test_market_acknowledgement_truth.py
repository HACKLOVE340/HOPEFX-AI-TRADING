"""A broker acknowledgement is not evidence that a market order filled."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import trading
from api.auth import TokenPayload, get_current_user
from brokers.base import MarketOrderResult, Order, OrderSide, OrderStatus, OrderType
from brokers.paper_trading import PaperTradingBroker
from core.account_registry import reset_account_registry
from core.app_state import app_state
from core.metrics import ORDERS_TOTAL
from research.pipeline import paper_trading_gate
from risk.manager import RiskManager


@pytest.fixture
def http_app(monkeypatch):
    """A `TestClient` on the route production serves, with a paper broker and no network effects.

    This file used to import the `legacy` fixture from `tests/unit/test_trading_route_safety_parity.py`,
    which built `api/server.py`'s compatibility app. That surface was deleted on owner decision
    2026-11-18 and the import went dead — `scripts/ci/gate_broken_imports.py` is what said so, which is
    the gate doing its job: retargeting one file silently orphaned another file's fixture. The
    scaffolding lives here now, mounted on `api/trading.py`'s router, because the contract under test
    (an acknowledgement is not a fill) belongs to the route clients actually call.
    """
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("BROKER_TYPE", "paper")
    monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
    monkeypatch.setattr(PaperTradingBroker, "_init_redis_state", lambda self: None)
    reset_account_registry()
    shared = PaperTradingBroker(slippage_model="zero")
    shared.connected = True
    shared.update_market_price("XAUUSD", 2000)
    monkeypatch.setattr(trading, "app_state", app_state)
    monkeypatch.setattr(app_state, "broker", shared)
    monkeypatch.setattr(app_state, "risk_manager", RiskManager(initial_balance=10000))
    monkeypatch.setattr(app_state, "price_engine", None)
    monkeypatch.setattr(app_state, "db_session_factory", None)
    monkeypatch.setattr(trading, "_order_rl_cache", {})
    user = TokenPayload(sub="alice", role="trader")
    app = FastAPI()
    app.include_router(trading.router)
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        yield TestClient(app), shared, user
    finally:
        reset_account_registry()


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
    metric = _child(status="filled")
    return messages, gate, metric, metric._value.get()


def _child(*, status: str):
    """The `ORDERS_TOTAL` child for one outcome.

    `_record_fill` labels the counter with what it recorded — `status="partial" if is_partial else
    "filled"` at `api/trading.py:1918`, beside a comment saying metrics must distinguish the two —
    so each test has to read the child its own outcome produced. Reading one fixed child for every
    case makes the partial assertion unsatisfiable, and makes the pending assertions unfalsifiable
    by the failure they are guarding against: a fill recorded under the wrong label.
    """
    return ORDERS_TOTAL.labels(symbol="XAUUSD", side="buy", status=status)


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
    # Captured around the call, not in the fixture: the child this assertion is about only exists
    # once `_record_fill` has decided the outcome was partial.
    partial = _child(status="partial")
    partial_before = partial._value.get()
    result = await trading._record_fill(request(), acknowledgement, "alice")
    assert result["status"] == "partial"
    assert result["filled_quantity"] == 0.5
    assert result["filled_price"] == 2000
    assert messages[0][2]["data"]["quantity"] == 0.5
    assert messages[0][2]["data"]["price"] == 2000
    assert gate.fill_count == 1
    # Both halves of the contract `api/trading.py:1918` states: a partial fill is counted, and it
    # is counted as a partial. Either assertion alone survives a wrong implementation — a counter
    # that never moves passes the second, and one that lumps every outcome into `filled` passes the
    # first, which is exactly what this test used to assert (`before + 1` on the `filled` child,
    # unsatisfiable against a product that deliberately labels the two apart).
    assert partial._value.get() == partial_before + 1, "a partial fill was not counted as a partial"
    assert metric._value.get() == before, "a partial fill also moved the `filled` child"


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


def test_http_acceptance_keeps_pending_status(http_app, effects, monkeypatch):
    """An `accepted` acknowledgement over HTTP must not be booked as a fill.

    `average_price` became `filled_price` with the retarget: the deleted compatibility route returned
    a hand-shaped dict, while `api/trading.py` answers through `OrderResponse`, which names the field
    `filled_price` and documents why ("measured fills only when confirmed"). Two spellings of the same
    idea on two routes is the duplicate's cost in one field name — and the canonical one is the shape
    clients see in production.
    """
    client, _, _ = http_app
    messages, gate, metric, before = effects
    monkeypatch.setattr(trading, "_get_kill_switch", lambda: SimpleNamespace(is_active=lambda: False))

    async def submit(order, user_id, **_kwargs):  # the route now also passes client_order_id
        return {"order_id": "pending-http", "status": "accepted"}

    monkeypatch.setattr(trading, "_route_to_broker", submit)
    response = client.post("/api/trading/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 0.1})
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "accepted"
    assert response.json()["filled_quantity"] == 0
    assert response.json()["filled_price"] is None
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


def test_uncertain_http_response_is_an_outcome_unknown_502(http_app, effects, monkeypatch):
    """Changed 2026-11-25: an unverified fill used to be a 201 with ``status: "uncertain"``,
    stored as a completed Idempotency-Key. It is now a 502 that names the client order id
    to reconcile, and the key stays reserved as UNKNOWN. Still: no fill is announced."""
    client, _, _ = http_app
    messages, gate, metric, before = effects
    monkeypatch.setattr(trading, "_get_kill_switch", lambda: SimpleNamespace(is_active=lambda: False))

    async def submit(order, user_id, **_kwargs):
        return {"order_id": "uncertain-http", "status": "filled", "quantity": order.quantity}

    monkeypatch.setattr(trading, "_route_to_broker", submit)
    # Both mounted spellings of the canonical order route — `/order` is a schema-hidden alias — rather
    # than canonical-plus-compatibility: the second no longer exists, and the alias is the pair whose
    # agreement actually has to hold, since one handler serves both and a divergence would mean the
    # alias drifted into its own body.
    for path in ("/api/trading/orders", "/api/trading/order"):
        response = client.post(path, json={"symbol": "XAUUSD", "side": "buy", "quantity": 0.1})
        assert response.status_code == 502, response.text
        detail = str(response.json().get("detail", "")).lower()
        assert "unknown" in detail
        assert "reconcile" in detail and "client order id hopefx-" in detail
    assert messages == []
    assert gate.fill_count == 0
    assert metric._value.get() == before
