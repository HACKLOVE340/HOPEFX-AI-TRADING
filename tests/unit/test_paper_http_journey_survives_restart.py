# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A whole personal paper-trading journey over HTTP, then a restart.

fresh quote -> market order -> position opens -> price move changes unrealised
P&L -> partial close -> full close -> balance, equity, trade history and
performance all agree with the simulated transactions -> the process "restarts"
(the app, the account registry, every broker object and the in-process price feed
are rebuilt from nothing) and the same figures come back from the persisted state.

The only thing that survives the restart is the fake Redis server, which is what
production persistence is. If the broker stops writing a field the restore needs,
the post-restart assertions fail; they are not satisfied by in-memory objects.

Money: 0.1 units of XAUUSD bought at 2000 (small enough for the position-size gate,
which is left exactly as it is).
  * price 2010  -> unrealised +1, balance unchanged
  * partial close of 0.05 at 2010 -> realised +0.5, balance 10000.5
  * price 2020, close the remaining 0.05 -> realised +1, balance 10001.5
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from brokers.paper_trading import PaperTradingBroker
from core.account_registry import get_account_registry, reset_account_registry

pytestmark = pytest.mark.unit

START = 10_000.0
ENTRY = 2000.0
QTY = 0.1
HALF = 0.05


class _Feed:
    """A market-data feed whose quote is always fresh and whose price the test moves."""

    def __init__(self, price: float) -> None:
        self.price = price

    def get_last_price(self, symbol: str):
        return SimpleNamespace(bid=self.price, ask=self.price, mid=self.price, timestamp=time.time())


@pytest.fixture
def redis_server():
    fakeredis = pytest.importorskip("fakeredis")
    return fakeredis.FakeStrictRedis()


@pytest.fixture
def process(monkeypatch, redis_server):
    """Return ``boot()``: build a brand-new "process" sharing only the Redis server."""
    from api import trading
    from core.app_state import app_state
    from execution.redis_state import RedisStateStore
    from risk.manager import RiskManager

    monkeypatch.setenv("BROKER_TYPE", "paper")
    monkeypatch.setenv("INITIAL_BALANCE", str(int(START)))
    monkeypatch.setenv("PAPER_SLIPPAGE_MODEL", "zero")
    # Deliberately NOT setting PAPER_RAISE_ON_STALE: a real, fresh quote is required.
    monkeypatch.delenv("PAPER_RAISE_ON_STALE", raising=False)
    for key in ("OANDA_API_KEY", "OANDA_ACCOUNT_ID", "ALPACA_API_KEY", "ALPACA_SECRET_KEY", "REDIS_URL"):
        monkeypatch.delenv(key, raising=False)

    def _init_redis_state(self):
        self._redis_state = RedisStateStore(redis_server, namespace=self._redis_namespace, state_ttl=None)

    monkeypatch.setattr(PaperTradingBroker, "_init_redis_state", _init_redis_state)
    monkeypatch.setattr(trading, "app_state", app_state)
    monkeypatch.setattr(trading, "_get_kill_switch", lambda: SimpleNamespace(is_active=lambda: False))
    monkeypatch.setattr(app_state, "broker", None)
    monkeypatch.setattr(app_state, "db_session_factory", None)
    monkeypatch.setattr(app_state, "risk_manager", RiskManager(initial_balance=100000))

    def boot(price: float):
        """Throw every in-process object away and rebuild the app from scratch."""
        import api.broker as broker_api
        import api.performance as performance_api
        from api.auth import TokenPayload, get_current_user, require_role

        reset_account_registry()
        feed = _Feed(price)
        monkeypatch.setattr(app_state, "price_engine", feed)
        app = FastAPI()
        app.include_router(broker_api.router)
        app.include_router(trading.router)
        app.include_router(performance_api.router)
        user = TokenPayload(sub="alice", role="trader")
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[require_role("trader")] = lambda: user
        app.dependency_overrides[require_role("user")] = lambda: user
        return app, feed

    yield boot
    reset_account_registry()


def _snapshot(client: TestClient) -> dict:
    """Every user-visible figure the journey asserts on, read over HTTP."""
    account = client.get("/api/trading/account").json()
    return {
        "balance": account["balance"],
        "equity": account["equity"],
        "open_trades": account["open_trades"],
        "total_pnl": account["total_pnl"],
        "positions": client.get("/api/trading/positions").json(),
        "trades": client.get("/api/trading/trades").json()["trades"],
        "perf_trades": client.get("/api/performance/account").json()["total_trades"],
        "summary_trades": client.get("/api/trading/performance/summary").json()["total_trades"],
        "curve_last": client.get("/api/trading/equity-curve").json()[-1]["equity"],
    }


@pytest.mark.asyncio
async def test_the_paper_journey_agrees_with_itself_and_survives_a_restart(process):
    app, feed = process(ENTRY)
    with TestClient(app) as client:
        # --- fresh quote -> market order -> position opens --------------------
        placed = client.post("/api/trading/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": QTY})
        assert placed.status_code == 201, placed.text
        assert placed.json()["filled_price"] == pytest.approx(ENTRY)
        positions = client.get("/api/trading/positions").json()
        assert len(positions) == 1
        assert positions[0]["quantity"] == pytest.approx(QTY)
        assert positions[0]["entry_price"] == pytest.approx(ENTRY)

        # --- the price moves: unrealised P&L moves, cash does not -------------
        feed.price = 2010.0
        moved = _snapshot(client)
        assert moved["balance"] == pytest.approx(START)
        assert moved["equity"] == pytest.approx(START + 1.0)
        assert moved["open_trades"] == 1
        assert moved["trades"] == []
        assert moved["perf_trades"] == 0

        # --- partial close: half realised, half still open --------------------
        part = client.post("/api/trading/positions/XAUUSD/partial-close", json={"quantity": HALF})
        assert part.status_code == 200, part.text
        half = _snapshot(client)
        assert half["balance"] == pytest.approx(START + 0.5)
        assert half["equity"] == pytest.approx(START + 1.0)  # 0.5 realised + 0.5 unrealised
        assert len(half["positions"]) == 1
        assert half["positions"][0]["quantity"] == pytest.approx(HALF)
        assert half["positions"][0]["entry_price"] == pytest.approx(ENTRY)
        assert half["open_trades"] == 1

        # --- full close of the remainder at a further move --------------------
        feed.price = 2020.0
        closed = client.delete("/api/trading/positions/XAUUSD")
        assert closed.status_code == 200, closed.text
        final = _snapshot(client)

    realised = sorted(t["realized_pnl"] for t in final["trades"])
    assert realised == [pytest.approx(0.5), pytest.approx(1.0)]
    assert sum(t["realized_pnl"] for t in final["trades"]) == pytest.approx(1.5)
    assert final["positions"] == []
    assert final["open_trades"] == 0
    assert final["balance"] == pytest.approx(START + 1.5)
    assert final["equity"] == pytest.approx(START + 1.5)
    assert final["total_pnl"] == pytest.approx(1.5)
    # balance, history and performance all describe the same two closed trades
    assert final["balance"] - START == pytest.approx(sum(t["realized_pnl"] for t in final["trades"]))
    assert final["perf_trades"] == len(final["trades"]) == final["summary_trades"] == 2
    assert final["curve_last"] == pytest.approx(START + 1.5)

    # --- restart: nothing in memory survives, only the Redis server --------------
    app2, _feed2 = process(2020.0)
    assert get_account_registry().peek("alice") is None  # a genuinely empty registry
    with TestClient(app2) as client2:
        after = _snapshot(client2)

    assert after["positions"] == []
    assert after["balance"] == pytest.approx(final["balance"])
    assert after["equity"] == pytest.approx(final["equity"])
    assert after["total_pnl"] == pytest.approx(final["total_pnl"])
    assert sorted(t["realized_pnl"] for t in after["trades"]) == realised
    assert after["perf_trades"] == after["summary_trades"] == 2


@pytest.mark.asyncio
async def test_an_open_position_and_its_entry_survive_a_restart(process):
    """Restart in the middle of a trade: the position comes back at its ORIGINAL entry."""
    app, feed = process(ENTRY)
    with TestClient(app) as client:
        placed = client.post("/api/trading/orders", json={"symbol": "XAUUSD", "side": "buy", "quantity": QTY})
        assert placed.status_code == 201, placed.text
        feed.price = 2010.0
        assert client.post("/api/trading/positions/XAUUSD/partial-close", json={"quantity": HALF}).status_code == 200

    app2, feed2 = process(2050.0)  # the market is somewhere else when the process comes back
    assert get_account_registry().peek("alice") is None
    with TestClient(app2) as client2:
        positions = client2.get("/api/trading/positions").json()
        assert len(positions) == 1
        assert positions[0]["quantity"] == pytest.approx(HALF)
        # re-based on the market would be 2050; the entry must be the original 2000
        assert positions[0]["entry_price"] == pytest.approx(ENTRY)
        account = client2.get("/api/trading/account").json()
        assert account["balance"] == pytest.approx(START + 0.5)  # the realised half
        assert account["equity"] == pytest.approx(START + 0.5 + 2.5)  # + (2050 - 2000) * 0.05 unit
        feed2.price = 2050.0
        assert client2.delete("/api/trading/positions/XAUUSD").status_code == 200
        final = client2.get("/api/trading/account").json()
        assert final["balance"] == pytest.approx(START + 0.5 + 2.5)
        trades = client2.get("/api/trading/trades").json()["trades"]
        assert sorted(t["realized_pnl"] for t in trades) == [pytest.approx(0.5), pytest.approx(2.5)]
