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
            get_last_price=lambda symbol: SimpleNamespace(
                bid=2020, ask=2020, mid=2020, timestamp=time.time()
            )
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
    paper._commission_per_lot = 100000
    order = paper.place_order(
        "XAUUSD", OrderSide.BUY, OrderType.MARKET, 2, stop_loss=1900, take_profit=2200
    )
    restored = PaperTradingBroker()
    restored._redis_state = RedisStateStore(redis, namespace="alice")
    await restored.connect()
    assert restored.get_orders()[0].id == order.id
    assert restored.positions["XAUUSD"].stop_loss == pytest.approx(1900)
    assert restored.positions["XAUUSD"].entry_commission == pytest.approx(2)
    restored._commission_per_lot = 100000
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
    paper._commission_per_lot = 100000  # $1 per unit each way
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
        get_last_price=lambda symbol: SimpleNamespace(
            bid=2500, ask=2500, mid=2500, timestamp=time.time()
        )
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
    feed._on_price_update(
        Tick(symbol="XAUUSD", bid=1980, ask=1980, mid=1980, timestamp=time.time())
    )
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
            get_last_price=lambda symbol: SimpleNamespace(
                bid=2020, ask=2020, mid=2020, timestamp=time.time() - 600
            )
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
    from api import trading
    from api.auth import TokenPayload, get_current_user, require_role
    from core.app_state import app_state

    monkeypatch.setattr(app_state, "broker", None)
    monkeypatch.setattr(app_state, "price_engine", None)
    monkeypatch.setattr(trading, "app_state", app_state)
    monkeypatch.setattr(app_state, "db_session_factory", None)
    monkeypatch.setattr(trading, "_get_kill_switch", lambda: None)
    app = FastAPI()
    app.include_router(broker_api.router)
    app.include_router(trading.router)
    user = TokenPayload(sub="alice", role="trader")
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_role("trader")] = lambda: user
    return app, trading, user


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
    import fakeredis
    from execution.redis_state import RedisStateStore

    redis = fakeredis.FakeRedis()
    store = RedisStateStore(redis, namespace="alice", state_ttl=None)
    store.save_order({"id": "order-1"})
    store.save_position({"symbol": "XAUUSD", "quantity": 1})
    assert redis.ttl("hopefx:alice:orders:order-1") == -1
    assert redis.ttl("hopefx:alice:positions:XAUUSD") == -1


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
        placed = client.post(
            "/api/trading/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 0.1}
        )
        assert placed.status_code == 201, placed.text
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
        rejected = client.post(
            "/api/trading/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": 10}
        )
        assert rejected.status_code == 403, rejected.text
        assert not broker.positions


@pytest.mark.asyncio
async def test_handlers_expose_orders_history_and_pnl(http_app):
    _, trading, user = http_app
    account = (await get_account_registry().resolve(user.sub)).broker
    account.update_market_price("XAUUSD", 2000)
    fill = await trading._route_to_broker(
        trading.OrderRequest(symbol="XAUUSD", side="buy", quantity=2), user.sub
    )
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
            trading.OrderRequest(
                symbol="XAUUSD", side="buy", quantity=1, order_type="limit", price=1000
            ),
            user.sub,
        )
    assert exc.value.status_code == 422
    assert not (await get_account_registry().resolve(user.sub)).broker.positions


@pytest.mark.asyncio
async def test_position_modification_uses_owner_account(http_app):
    _, trading, user = http_app
    broker = (await get_account_registry().resolve(user.sub)).broker
    await broker.place_market_order("XAUUSD", "buy", 2)
    await trading.modify_position(
        "XAUUSD", trading.ModifyPositionRequest(stop_loss=1900), user=user
    )
    assert broker.positions["XAUUSD"].stop_loss == pytest.approx(1900)
    bob = (await get_account_registry().resolve("bob")).broker
    assert not bob.positions
