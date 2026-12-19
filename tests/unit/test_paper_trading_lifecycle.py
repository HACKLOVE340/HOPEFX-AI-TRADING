# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Broker-free paper lifecycle: real broker, registry and HTTP handlers.

These regressions fail on 26fc32f: opposite orders add exposure, fills/history
are invisible, probes invent capital, and modification uses the shared book.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from brokers.base import OrderSide, OrderType
from brokers.paper_trading import PaperTradingBroker
from core.account_registry import get_account_registry, reset_account_registry

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setenv("BROKER_TYPE", "paper")
    monkeypatch.setenv("INITIAL_BALANCE", "10000")
    monkeypatch.setenv("PAPER_SLIPPAGE_MODEL", "zero")
    monkeypatch.setenv("PAPER_RAISE_ON_STALE", "false")
    for key in ("OANDA_API_KEY", "OANDA_ACCOUNT_ID", "ALPACA_API_KEY", "ALPACA_SECRET_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(PaperTradingBroker, "_init_redis_state", lambda self: None)
    reset_account_registry()
    yield
    reset_account_registry()


@pytest.fixture
def paper():
    broker = PaperTradingBroker(slippage_model="zero")
    broker.connected = True
    broker.update_market_price("XAUUSD", 2000)
    return broker


@pytest.mark.parametrize(
    "sell,remaining,side,balance",
    [
        (1, 1, OrderSide.BUY, 10010),
        (2, 0, None, 10020),
        (3, 1, OrderSide.SELL, 10020),
    ],
)
def test_opposite_fill_nets_and_realizes(paper, sell, remaining, side, balance):
    paper.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)
    paper.update_market_price("XAUUSD", 2010)
    paper.place_order("XAUUSD", OrderSide.SELL, OrderType.MARKET, sell)
    assert paper.balance == pytest.approx(balance)
    if remaining:
        pos = paper.positions["XAUUSD"]
        assert pos.quantity == pytest.approx(remaining)
        assert pos.side == side
        assert pos.entry_price == pytest.approx(2000 if side == OrderSide.BUY else 2010)
    else:
        assert not paper.positions


@pytest.mark.parametrize("quantity", [0, -1, float("nan"), float("inf")])
def test_invalid_quantity_never_creates_a_fill(paper, quantity):
    with pytest.raises(ValueError):
        paper.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, quantity)
    assert not paper.orders
    assert not paper.positions


def test_marks_use_attached_feed(paper):
    paper.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)
    paper.set_price_feed(
        SimpleNamespace(
            get_last_price=lambda symbol: SimpleNamespace(bid=2020, ask=2020, mid=2020, timestamp=time.time())
        )
    )
    account = paper._get_account_info_sync()
    assert account.equity == pytest.approx(10040)
    assert paper.positions["XAUUSD"].current_price == pytest.approx(2020)


def test_orders_include_real_fills(paper):
    order = paper.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)
    assert paper.get_orders()[0].id == order.id


def test_stop_loss_closes_when_price_crosses(paper):
    paper.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2, stop_loss=1990)
    paper.update_market_price("XAUUSD", 1980)
    assert not paper.positions
    assert paper.balance == pytest.approx(9960)


@pytest.mark.asyncio
async def test_history_and_orders_restore_with_brackets_and_fees(paper):
    from tests.unit.test_paper_balance_survives_restart import _FakeRedis
    from execution.redis_state import RedisStateStore

    class Redis(_FakeRedis):
        def hset(self, key, field, value):
            self.kv.setdefault(key, {})[field] = value

        def hvals(self, key):
            return list(self.kv.get(key, {}).values())

    redis = Redis()
    paper._redis_state = RedisStateStore(redis, namespace="alice")
    paper._commission_per_lot = 100  # $1 per oz: 100 per 100-oz lot (D6/D7)
    order = paper.place_order(
        "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2, stop_loss=1900, take_profit=2200, client_order_id="restart-id"
    )
    restored = PaperTradingBroker()
    restored._redis_state = RedisStateStore(redis, namespace="alice")
    await restored.connect()
    assert restored.get_orders()[0].id == order.id
    replay = restored.place_order(
        "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2, stop_loss=1900, take_profit=2200, client_order_id="restart-id"
    )
    assert replay.id == order.id
    with pytest.raises(ValueError, match="different or unverifiable"):
        restored.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 3, client_order_id="restart-id")
    assert restored.positions["XAUUSD"].stop_loss == pytest.approx(1900)
    assert restored.positions["XAUUSD"].entry_commission == pytest.approx(2)
    restored._commission_per_lot = 100  # $1 per oz: 100 per 100-oz lot (D6/D7)
    restored.update_market_price("XAUUSD", 2010)
    restored.close_position("XAUUSD")
    again = PaperTradingBroker()
    again._redis_state = RedisStateStore(redis, namespace="alice")
    await again.connect()
    assert not again.positions
    assert again.get_closed_trades()[0].realized_pnl == pytest.approx(16)
    assert again.balance == pytest.approx(10016)


@pytest.mark.asyncio
async def test_partial_close_preserves_remaining_entry(paper):
    paper.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 3)
    paper.update_market_price("XAUUSD", 2010)
    paper.partial_close_position("XAUUSD", 1)
    assert paper.positions["XAUUSD"].quantity == pytest.approx(2)
    assert paper.positions["XAUUSD"].entry_price == pytest.approx(2000)
    assert paper.balance == pytest.approx(10010)


def test_closed_history_reconciles_both_commissions(paper):
    paper._commission_per_lot = 100  # $1 per oz: 100 per 100-oz lot (D6/D7)
    paper.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)
    paper.update_market_price("XAUUSD", 2010)
    assert paper.close_position("XAUUSD")
    history = paper.get_closed_trades()
    assert len(history) == 1
    assert history[0].realized_pnl == pytest.approx(16)
    assert history[0].commission == pytest.approx(4)
    assert paper.balance - paper.initial_balance == pytest.approx(16)


@pytest.mark.asyncio
async def test_registry_attaches_market_data(monkeypatch):
    from core.app_state import app_state

    feed = SimpleNamespace(
        get_last_price=lambda symbol: SimpleNamespace(bid=2500, ask=2500, mid=2500, timestamp=time.time())
    )
    monkeypatch.setattr(app_state, "price_engine", feed)
    account = await get_account_registry().resolve("alice")
    fill = await account.broker.place_market_order("XAUUSD", "buy", 1)
    assert fill.average_price == pytest.approx(2500)


@pytest.mark.asyncio
async def test_price_callback_protects_open_paper_position_without_polling(monkeypatch):
    from core.app_state import app_state
    from data.real_time_price_engine import RealTimePriceEngine, Tick

    feed = RealTimePriceEngine({"symbols": ["XAUUSD"]})
    monkeypatch.setattr(app_state, "price_engine", feed)
    paper = (await get_account_registry().resolve("alice")).broker
    paper.update_market_price("XAUUSD", 2000)
    await paper.place_market_order("XAUUSD", "buy", 1, stop_loss=1990)
    feed._on_price_update(Tick(symbol="XAUUSD", bid=1980, ask=1980, mid=1980, timestamp=time.time()))
    assert not paper.positions
    assert paper.balance == pytest.approx(9980)


@pytest.mark.asyncio
async def test_retired_price_feed_cannot_close_current_positions(monkeypatch):
    from core.app_state import app_state
    from data.real_time_price_engine import RealTimePriceEngine, Tick

    old = RealTimePriceEngine({"symbols": ["XAUUSD"]})
    monkeypatch.setattr(app_state, "price_engine", old)
    registry = get_account_registry()
    paper = (await registry.resolve("alice")).broker
    paper.update_market_price("XAUUSD", 2000)
    await paper.place_market_order("XAUUSD", "buy", 1, stop_loss=1990)
    monkeypatch.setattr(app_state, "price_engine", RealTimePriceEngine({"symbols": ["XAUUSD"]}))
    await registry.resolve("alice")
    old._on_price_update(Tick(symbol="XAUUSD", bid=1980, ask=1980, mid=1980, timestamp=time.time()))
    assert paper.positions
    assert paper.balance == pytest.approx(10000)


def test_strict_feed_rejects_repeated_old_tick(paper):
    from brokers.paper_trading import StalePriceError

    paper._raise_on_stale = True
    paper.set_price_feed(
        SimpleNamespace(
            get_last_price=lambda symbol: SimpleNamespace(bid=2020, ask=2020, mid=2020, timestamp=time.time() - 600)
        )
    )
    with pytest.raises(StalePriceError):
        paper.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1)
    assert not paper.orders


@pytest.mark.asyncio
async def test_paper_creation_failure_does_not_use_shared_book(monkeypatch):
    registry = get_account_registry()
    shared = SimpleNamespace()
    monkeypatch.setattr(registry, "_shared_broker", lambda: shared)

    async def fail(user_id):
        raise RuntimeError("injected storage failure")

    monkeypatch.setattr(registry, "_create_broker", fail)
    resolution = await registry.resolve("alice")
    assert resolution.broker is None
    assert not resolution.isolated


@pytest.fixture
def http_app(monkeypatch):
    import api.broker as broker_api
    import api.performance as performance_api
    from api import trading
    from api.auth import TokenPayload, get_current_user, require_role
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "broker", None)
    monkeypatch.setattr(app_state, "price_engine", None)
    monkeypatch.setattr(trading, "app_state", app_state)
    monkeypatch.setattr(app_state, "db_session_factory", None)
    monkeypatch.setattr(trading, "_get_kill_switch", lambda: SimpleNamespace(is_active=lambda: False))
    app = FastAPI()
    app.include_router(broker_api.router)
    app.include_router(trading.router)
    app.include_router(performance_api.router)
    user = TokenPayload(sub="alice", role="trader")
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_role("trader")] = lambda: user
    app.dependency_overrides[require_role("user")] = lambda: user
    return app, trading, user


@pytest.mark.asyncio
async def test_personal_equity_and_performance_follow_visible_trades(http_app, monkeypatch):
    from core.app_state import app_state

    app, _, user = http_app
    # An unrelated shared engine has fills; none belong to this user.
    shared = SimpleNamespace(
        _starting_equity=100000,
        _fill_history=[SimpleNamespace(filled_at=time.time(), pnl=500)],
        get_equity_history=lambda: [(time.time() - 60, 100000), (time.time(), 100500)],
    )
    monkeypatch.setattr(app_state, "broker", shared)
    monkeypatch.setattr(app_state, "hopefx_engine", shared, raising=False)
    alice = (await get_account_registry().resolve(user.sub)).broker
    alice.update_market_price("XAUUSD", 2000)
    with TestClient(app) as client:
        start = client.get("/api/performance/account").json()
        assert start["total_trades"] == 0
        assert client.get("/api/trading/equity-curve").json()[-1]["equity"] == pytest.approx(10000)
        await alice.place_market_order("XAUUSD", "buy", 2)
        alice.update_market_price("XAUUSD", 2010)
        open_info = client.get("/api/trading/account").json()
        assert open_info["balance"] == pytest.approx(10000)
        assert open_info["equity"] == pytest.approx(10020)
        assert client.get("/api/trading/equity-curve").json()[-1]["equity"] == pytest.approx(10020)
        assert client.get("/api/performance/account").json()["total_trades"] == 0
        assert client.delete("/api/trading/positions/XAUUSD").status_code == 200
        closed = client.get("/api/trading/trades").json()["trades"]
        assert len(closed) == 1
        assert closed[0]["realized_pnl"] == pytest.approx(20)
        assert client.get("/api/performance/account").json()["total_trades"] == 1
        assert client.get("/api/trading/equity-curve").json()[-1]["equity"] == pytest.approx(10020)
        assert client.get("/api/trading/account").json()["balance"] == pytest.approx(10020)
        assert client.get("/api/trading/performance/summary").json()["total_trades"] == 1
        weekly = client.get("/api/performance/account/weekly")
        assert weekly.status_code == 200
        assert weekly.json()["total_trades"] == 1
        bob = (await get_account_registry().resolve("bob")).broker
        bob.update_market_price("EURUSD", 1.1)
        await bob.place_market_order("EURUSD", "buy", 1)
        bob.update_market_price("EURUSD", 1.2)
        bob.close_position("EURUSD")
        export = client.get("/api/performance/export?format=json")
        assert export.status_code == 200
        assert export.json()["total"] == 1
        assert export.json()["trades"][0]["symbol"] == "XAUUSD"
        csv_export = client.get("/api/performance/export?format=csv")
        assert csv_export.status_code == 200
        assert "XAUUSD" in csv_export.text and "EURUSD" not in csv_export.text
        pdf_export = client.get("/api/performance/export?format=pdf")
        assert pdf_export.status_code == 200
        assert pdf_export.content.startswith(b"%PDF")
        assert client.get("/api/performance/export?format=xlsx").status_code == 400
        attribution = client.get("/api/performance/attribution").json()
        assert attribution["total_pnl"] == pytest.approx(20)
        assert attribution["by_signal_source"] == []


@pytest.mark.asyncio
async def test_personal_paper_requires_real_quote_by_default(monkeypatch):
    from brokers.paper_trading import StalePriceError

    monkeypatch.delenv("PAPER_RAISE_ON_STALE")
    paper = (await get_account_registry().resolve("alice")).broker
    with pytest.raises(StalePriceError):
        await paper.place_market_order("XAUUSD", "buy", 1)
    assert not paper.orders


@pytest.mark.asyncio
async def test_account_websocket_uses_personal_outcomes(monkeypatch):
    from api.ws_live import _build_account_message
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "risk_manager", SimpleNamespace(win_rate=99, sharpe_ratio=8))
    alice = (await get_account_registry().resolve("alice")).broker
    alice.update_market_price("XAUUSD", 2000)
    await alice.place_market_order("XAUUSD", "buy", 1)
    alice.update_market_price("XAUUSD", 2010)
    alice.close_position("XAUUSD")
    bob = (await get_account_registry().resolve("bob")).broker
    assert (await _build_account_message(alice))["data"]["win_rate"] == 100
    bob_message = (await _build_account_message(bob))["data"]
    assert bob_message["win_rate"] is None
    assert bob_message["sharpe_ratio"] is None


@pytest.mark.asyncio
async def test_signal_engine_does_not_auto_trade_when_engine_autostart_is_off(monkeypatch):
    from core import signal_engine

    monkeypatch.setenv("ENGINE_AUTOSTART", "false")
    monkeypatch.setattr(signal_engine, "_AUTO_TRADE", True)
    monkeypatch.setattr(signal_engine, "_check_live_trading_gate", lambda: True)
    called = []

    async def size(*args):
        called.append("risk")
        return 1

    async def fill(*args):
        called.append("fill")

    monkeypatch.setattr(signal_engine, "_assess_risk_and_size", size)
    monkeypatch.setattr(signal_engine, "_place_order_and_notify", fill)
    await signal_engine._execute_if_approved(
        SimpleNamespace(broker=object(), risk_manager=object()),
        "XAUUSD",
        {
            "direction": "BUY",
            "signal_grade": "STRONG",
            "signal_strength_score": 0.9,
            "confidence": 0.9,
            "prediction_measured": True,
        },
    )
    assert called == []

    monkeypatch.setenv("ENGINE_AUTOSTART", "true")
    await signal_engine._execute_if_approved(
        SimpleNamespace(broker=SimpleNamespace(), risk_manager=SimpleNamespace()),
        "XAUUSD",
        {
            "direction": "BUY",
            "signal_grade": "STRONG",
            "signal_strength_score": 0.9,
            "confidence": 0.9,
            "prediction_measured": True,
        },
    )
    assert called == ["risk", "fill"]


@pytest.mark.asyncio
async def test_signal_engine_requires_measured_prediction_proof_before_auto_trade(monkeypatch):
    from core import signal_engine

    monkeypatch.setenv("ENGINE_AUTOSTART", "true")
    monkeypatch.setattr(signal_engine, "_AUTO_TRADE", True)
    monkeypatch.setattr(signal_engine, "_check_live_trading_gate", lambda: True)
    called = []

    async def size(*args):
        called.append("risk")
        return 1

    async def fill(*args):
        called.append("fill")

    monkeypatch.setattr(signal_engine, "_assess_risk_and_size", size)
    monkeypatch.setattr(signal_engine, "_place_order_and_notify", fill)
    state = SimpleNamespace(broker=object(), risk_manager=object())
    payload = {
        "direction": "BUY",
        "signal_grade": "STRONG",
        "signal_strength_score": 0.9,
        "confidence": 0.9,
    }

    # Missing or explicitly unmeasured provenance must fail closed before risk
    # sizing or order placement. Only an explicit measured proof may proceed.
    await signal_engine._execute_if_approved(state, "XAUUSD", payload)
    await signal_engine._execute_if_approved(
        state,
        "XAUUSD",
        {**payload, "prediction_measured": False},
    )
    assert called == []

    await signal_engine._execute_if_approved(
        state,
        "XAUUSD",
        {**payload, "prediction_measured": True},
    )
    assert called == ["risk", "fill"]


def test_http_probe_creates_real_paper_account_without_shared_broker(http_app):
    app, _, _ = http_app
    with TestClient(app) as client:
        probe = client.post("/api/broker/test-connection", json={"type": "paper"})
        assert probe.status_code == 200
        assert probe.json()["ok"]
        assert float(probe.json()["balance"].replace(",", "")) == pytest.approx(10000)
        status = client.get("/api/broker/status").json()["broker"]
        assert status["connected"]
        assert status["broker_type"] == "paper"
        assert status["balance"] == pytest.approx(10000)
        assert client.get("/api/trading/balance").json()["balance"] == pytest.approx(10000)


@pytest.mark.asyncio
async def test_zero_paper_balance_is_measured_not_replaced(http_app):
    app, _, user = http_app
    broker = (await get_account_registry().resolve(user.sub)).broker
    broker.balance = 0
    with TestClient(app) as client:
        assert client.get("/api/broker/status").json()["broker"]["balance"] == pytest.approx(0)
        probe = client.post("/api/broker/test-connection", json={"type": "paper"}).json()
        assert float(probe["balance"].replace(",", "")) == pytest.approx(0)


def test_paper_http_endpoints_require_authentication(http_app):
    app, _, _ = http_app
    app.dependency_overrides.clear()
    with TestClient(app) as client:
        for method, path in (
            ("get", "/api/trading/balance"),
            ("get", "/api/broker/status"),
            ("post", "/api/trading/orders"),
        ):
            assert getattr(client, method)(path).status_code in (401, 403)


def test_paper_working_state_survives_a_week_without_activity():
    from tests.unit.test_paper_balance_survives_restart import _FakeRedis
    from execution.redis_state import RedisStateStore

    class RecordingRedis(_FakeRedis):
        def __init__(self):
            super().__init__()
            self.expirations = {}

        def set(self, key, value, ex=None):
            super().set(key, value, ex=ex)
            self.expirations[key] = ex

    redis = RecordingRedis()
    store = RedisStateStore(redis, namespace="alice", state_ttl=None)
    store.save_order({"id": "order-1"})
    store.save_position({"symbol": "XAUUSD", "quantity": 1})
    assert redis.expirations == {
        "hopefx:alice:orders:order-1": None,
        "hopefx:alice:positions:XAUUSD": None,
    }


@pytest.mark.asyncio
async def test_http_market_lifecycle_runs_real_risk_checks(http_app, monkeypatch):
    from core.app_state import app_state
    from risk.manager import RiskManager

    app, _, user = http_app
    shared_risk = RiskManager(initial_balance=100000)
    monkeypatch.setattr(app_state, "risk_manager", shared_risk)
    broker = (await get_account_registry().resolve(user.sub)).broker
    broker.update_market_price("XAUUSD", 2000)
    with TestClient(app) as client:
        placed = client.post("/api/trading/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 0.1})
        assert placed.status_code == 201, placed.text
        assert placed.json()["filled_price"] == pytest.approx(2000)
        assert len(client.get("/api/trading/positions").json()) == 1
        broker.update_market_price("XAUUSD", 2010)
        closed = client.delete("/api/trading/positions/XAUUSD")
        assert closed.status_code == 200, closed.text
        assert client.get("/api/trading/balance").json()["balance"] == pytest.approx(10001)
        assert shared_risk._state.account_equity == pytest.approx(100000)


@pytest.mark.asyncio
async def test_broker_free_order_still_enforces_position_size(http_app, monkeypatch):
    from core.app_state import app_state
    from risk.manager import RiskManager

    app, _, user = http_app
    monkeypatch.setattr(app_state, "risk_manager", RiskManager(initial_balance=10000))
    broker = (await get_account_registry().resolve(user.sub)).broker
    broker.update_market_price("XAUUSD", 2000)
    with TestClient(app) as client:
        rejected = client.post("/api/trading/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 10})
        assert rejected.status_code == 403, rejected.text
        assert not broker.positions


@pytest.mark.asyncio
async def test_handlers_expose_orders_history_and_pnl(http_app):
    _, trading, user = http_app
    account = (await get_account_registry().resolve(user.sub)).broker
    account.update_market_price("XAUUSD", 2000)
    fill = await trading._route_to_broker(trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=2), user.sub)
    orders = await trading.get_orders(user=user, status_filter="filled", limit=50, offset=0)
    assert [o["order_id"] for o in orders["orders"]] == [fill.id]
    assert orders["orders"][0]["price"] == pytest.approx(2000)
    positions = await trading.get_positions(user=user)
    assert len(positions) == 1
    account.update_market_price("XAUUSD", 2010)
    await trading.close_position("XAUUSD", user=user)
    trades = await trading._query_trades(user.sub, "XAUUSD", 50, 0)
    assert len(trades) == 1
    assert trades[0].realized_pnl == pytest.approx(20)
    summary = await trading.get_account(user=user)
    assert summary["balance"] == pytest.approx(10020)
    assert summary["total_pnl"] == pytest.approx(20)
    assert summary["open_trades"] == 0


@pytest.mark.asyncio
async def test_nonmarket_request_is_not_silently_executed_at_market(http_app):
    _, trading, user = http_app
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        await trading._route_to_broker(
            trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=1, order_type="limit", price=1000),
            user.sub,
        )
    assert exc.value.status_code == 422
    assert not (await get_account_registry().resolve(user.sub)).broker.positions


@pytest.mark.asyncio
async def test_position_modification_uses_owner_account(http_app, monkeypatch):
    from core.app_state import app_state as shared_state
    from risk.manager import RiskConfig, RiskManager

    _, trading, user = http_app
    # PATCH /positions/{id} runs the modify risk gate now, and the gate refuses (503) while no risk
    # manager is in force — which is right, and is why this fixture needs one. Production installs it
    # at startup; the test app_state has never been through startup. The ceiling is wide on purpose:
    # this test is about whose account gets modified, and a refusal here would be about sizing instead.
    monkeypatch.setattr(
        shared_state,
        "risk_manager",
        RiskManager(config=RiskConfig(max_position_size_pct=0.99), initial_balance=10_000.0),
        raising=False,
    )
    broker = (await get_account_registry().resolve(user.sub)).broker
    await broker.place_market_order("XAUUSD", "buy", 2)
    # 3150 rather than a round 1900: the paper fill is ~3300 per ounce, so a stop at 1900 on two lots
    # is 28 % of the account and the risk gate refuses it (403) — correctly, and for reasons that have
    # nothing to do with what this test asserts. Inside the ceiling, the assertion stays about scoping.
    await trading.modify_position("XAUUSD", trading.ModifyPositionRequest(stop_loss=3150), user=user)
    assert broker.positions["XAUUSD"].stop_loss == pytest.approx(3150)
    bob = (await get_account_registry().resolve("bob")).broker
    assert not bob.positions


@pytest.mark.asyncio
async def test_market_order_forwards_client_id_to_paper_duplicate_guard(paper):
    first = await paper.place_market_order("XAUUSD", "buy", 1, client_order_id="rest-id")
    replay = await paper.place_market_order("XAUUSD", "buy", 1, client_order_id="rest-id")
    assert replay.id == first.id
    assert paper.positions["XAUUSD"].quantity == pytest.approx(1)
    assert len(paper.orders) == 1
    assert first.metadata["client_order_id"] == "rest-id"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "overrides",
    [
        {"quantity": 2},
        {"side": "sell"},
        {"stop_loss": 1900},
        {"take_profit": 2100},
        {"model_version": "other"},
    ],
)
async def test_paper_client_id_never_replays_a_different_order(paper, overrides):
    args = {"symbol": "XAUUSD", "side": "buy", "quantity": 1, "client_order_id": "bound"}
    first = await paper.place_market_order(**args)
    with pytest.raises(ValueError, match="different or unverifiable"):
        await paper.place_market_order(**{**args, **overrides})
    assert paper.positions["XAUUSD"].quantity == pytest.approx(1)
    assert list(paper.orders) == [first.id]


@pytest.mark.asyncio
async def test_legacy_client_id_without_intent_cannot_be_replayed_as_verified(paper):
    first = await paper.place_market_order("XAUUSD", "buy", 1, client_order_id="legacy")
    first.metadata.pop("paper_order_intent")
    with pytest.raises(ValueError, match="different or unverifiable"):
        await paper.place_market_order("XAUUSD", "buy", 1, client_order_id="legacy")
    assert paper.positions["XAUUSD"].quantity == pytest.approx(1)
