"""Production broker methods must use the shared paper-account transaction."""

import asyncio
from contextlib import nullcontext
from copy import deepcopy
from types import SimpleNamespace
import time

import pytest

from brokers.base import OrderSide, OrderType
from brokers.paper_trading import PaperTradingBroker

pytestmark = pytest.mark.unit


class _Snapshot:
    def __init__(self, initial):
        self.state = deepcopy(initial)
        self.saves = 0

    def account_lock(self):
        return nullcontext()

    def load_balance(self):
        return self.state["balance"]

    def load_state_on_boot(self):
        return deepcopy(self.state)

    def load_paper_trades(self):
        return deepcopy(self.state["trades"])

    def load_equity_history(self):
        return deepcopy(self.state["equity_history"])

    def save_account_snapshot(self, **snapshot):
        self.saves += 1
        self.state = deepcopy(snapshot)

    def has_open_position_for_symbol(self, symbol):
        normalized = symbol.replace("/", "").replace("_", "").upper()
        return any(
            pos["symbol"].replace("/", "").replace("_", "").upper() == normalized
            for pos in self.state["positions"]
        )


def _broker(monkeypatch, store=None):
    monkeypatch.setattr(PaperTradingBroker, "_init_redis_state", lambda self: None)
    broker = PaperTradingBroker(namespace="same-user", slippage_model="zero")
    broker.connected = True
    broker._raise_on_stale = False
    broker._redis_state = store
    return broker


def test_direct_entries_from_two_workers_share_one_book(monkeypatch):
    first = _broker(monkeypatch)
    store = _Snapshot(first._snapshot_payload())
    first._redis_state = store
    second = _broker(monkeypatch, store)

    first.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1)
    second.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 2)

    assert len(store.state["positions"]) == 1
    assert store.state["positions"][0]["quantity"] == 3


def test_direct_price_bracket_close_persists_before_another_worker_reads(monkeypatch):
    first = _broker(monkeypatch)
    store = _Snapshot(first._snapshot_payload())
    first._redis_state = store
    second = _broker(monkeypatch, store)

    first.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1, take_profit=3400)
    first.update_market_price("XAUUSD", 3410)
    assert not store.state["positions"]
    assert len(store.state["trades"]) == 1
    assert asyncio.run(second.get_positions()) == []
    assert len(second.get_closed_trades()) == 1


def test_account_read_closes_triggered_bracket_in_shared_snapshot(monkeypatch):
    first = _broker(monkeypatch)
    store = _Snapshot(first._snapshot_payload())
    first._redis_state = store
    first.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1, take_profit=3400)
    first.market_prices["XAUUSD"] = 3410

    assert asyncio.run(first.get_positions()) == []
    assert not store.state["positions"]
    assert len(store.state["trades"]) == 1


def test_feed_callback_restores_exposure_before_bracket_close(monkeypatch):
    from core.account_registry import AccountRegistry

    first = _broker(monkeypatch)
    store = _Snapshot(first._snapshot_payload())
    first._redis_state = store
    first.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1, take_profit=3400)

    stale_worker = _broker(monkeypatch, store)
    assert stale_worker.positions == {}
    registry = AccountRegistry()
    registry._brokers["same-user"] = stale_worker
    registry._on_price_tick(
        SimpleNamespace(symbol="XAUUSD", bid=3410, ask=3410, mid=3410, timestamp=time.time())
    )

    assert store.state["positions"] == []
    assert len(store.state["trades"]) == 1


def test_feed_tick_does_not_snapshot_an_unexposed_account(monkeypatch):
    from core.account_registry import AccountRegistry

    broker = _broker(monkeypatch)
    store = _Snapshot(broker._snapshot_payload())
    broker._redis_state = store
    registry = AccountRegistry()
    registry._brokers["same-user"] = broker
    registry._on_price_tick(
        SimpleNamespace(symbol="XAUUSD", bid=3410, ask=3410, mid=3410, timestamp=time.time())
    )
    assert store.saves == 0


def test_position_index_probe_matches_symbol_aliases():
    from execution.redis_state import RedisStateStore
    from tests.unit.test_paper_balance_survives_restart import _FakeRedis

    store = RedisStateStore(_FakeRedis(), namespace="alias-probe", state_ttl=None)
    assert store.has_open_position_for_symbol("XAUUSD") is False
    store.save_position({"symbol": "XAU_USD", "entry_price": 3300})
    assert store.has_open_position_for_symbol("XAUUSD") is True


def test_multiworker_direct_order_refuses_when_redis_is_unavailable(monkeypatch):
    monkeypatch.setenv("API_WORKERS", "2")
    broker = _broker(monkeypatch)

    with pytest.raises(RuntimeError, match="Redis is required"):
        broker.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1)
    with pytest.raises(RuntimeError, match="Redis is required"):
        asyncio.run(broker.get_positions())
    with pytest.raises(RuntimeError, match="Redis is required"):
        broker.get_equity_history()
    assert broker.positions == {}
    assert broker.orders == {}


def test_close_all_uses_shared_book_when_local_worker_is_stale(monkeypatch):
    first = _broker(monkeypatch)
    store = _Snapshot(first._snapshot_payload())
    first._redis_state = store
    first.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1)

    stale_worker = _broker(monkeypatch, store)
    assert stale_worker.positions == {}
    assert asyncio.run(stale_worker.close_all_positions()) == ["XAUUSD"]
    assert store.state["positions"] == []


def test_equity_curve_read_restores_without_rewriting_snapshot(monkeypatch):
    first = _broker(monkeypatch)
    store = _Snapshot(first._snapshot_payload())
    first._redis_state = store
    first.place_order("XAUUSD", OrderSide.BUY, OrderType.MARKET, 1)
    stale_worker = _broker(monkeypatch, store)
    prior = deepcopy(store.state)

    assert stale_worker.get_equity_history() == prior["equity_history"]
    assert store.state == prior
