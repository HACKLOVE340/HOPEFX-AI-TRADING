"""F-45: a real caller must not move a loop-bound DB pool into asyncio.run()."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from api import performance
from database import async_connection
from database.repositories.trade_repository import TradeRepository


class _LoopBoundPool:
    def __init__(self):
        self.owner_loop = asyncio.get_running_loop()
        self.calls = 0
        self.fail = False

    @asynccontextmanager
    async def session(self):
        assert asyncio.get_running_loop() is self.owner_loop, "pool used from another event loop"
        self.calls += 1
        if self.fail:
            raise OSError("injected store outage")
        yield object()


def _curve():
    now = datetime.now(UTC)
    return performance._build_equity_points([(now + timedelta(seconds=i), 100000 + i) for i in range(139)], 100000)


def _set_pool(monkeypatch, rows):
    pool = _LoopBoundPool()
    monkeypatch.setattr(async_connection, "_default_pool", pool)

    async def read(self, session, **kwargs):
        assert asyncio.get_running_loop() is pool.owner_loop
        await asyncio.sleep(0)
        return rows

    monkeypatch.setattr(TradeRepository, "get_recent", read)

    async def counts(self, session):
        assert asyncio.get_running_loop() is pool.owner_loop
        values = [r.realized_pnl for r in rows]
        return len(rows), len(values), sum(v > 0 for v in values)

    monkeypatch.setattr(TradeRepository, "closed_performance_counts", counts)
    return pool


@pytest.mark.asyncio
async def test_public_route_counts_rows_on_the_pool_loop_not_a_new_thread_loop(monkeypatch):
    pool = _set_pool(monkeypatch, [SimpleNamespace(realized_pnl=10), SimpleNamespace(realized_pnl=-4)])
    monkeypatch.setattr(performance, "_load_equity_curve", _curve)
    stats = await performance.public_performance()
    assert stats.total_trades == 2, "a healthy loop-bound store was reported unreadable"
    assert stats.equity_samples == 138
    assert stats.win_rate == 50
    assert pool.calls == 1


@pytest.mark.asyncio
async def test_a_confirmed_empty_store_is_zero_not_unmeasured(monkeypatch):
    _set_pool(monkeypatch, [])
    monkeypatch.setattr(performance, "_load_equity_curve", _curve)
    stats = await performance.public_performance()
    assert stats.total_trades == 0
    assert stats.win_rate is None


@pytest.mark.asyncio
async def test_an_actual_store_outage_remains_unmeasured(monkeypatch):
    pool = _set_pool(monkeypatch, [])
    pool.fail = True
    monkeypatch.setattr(performance, "_load_equity_curve", _curve)
    stats = await performance.public_performance()
    assert stats.total_trades is None
    assert "could not be read" in stats.note


@pytest.mark.asyncio
async def test_equity_history_db_branch_uses_the_same_owner_loop(monkeypatch):
    from core.app_state import app_state

    now = datetime.now(UTC)
    _set_pool(
        monkeypatch,
        [
            SimpleNamespace(realized_pnl=10, exit_time=now),
            SimpleNamespace(realized_pnl=-4, exit_time=now + timedelta(seconds=1)),
        ],
    )
    monkeypatch.setattr(app_state, "hopefx_engine", None, raising=False)
    monkeypatch.setattr(app_state, "broker", None, raising=False)
    curve = await asyncio.to_thread(performance._load_equity_curve)
    assert len(curve) == 3
    assert curve[-1].equity == 100006


@pytest.mark.asyncio
async def test_sync_bridge_refuses_to_block_its_own_loop(monkeypatch):
    pool = _set_pool(monkeypatch, [])
    with pytest.raises(RuntimeError, match="owner loop"):
        performance._read_default_pool_trades(status="closed", limit=10)
    assert pool.calls == 0


@pytest.mark.asyncio
async def test_pool_records_and_clears_its_owner(tmp_path):
    pool = async_connection.AsyncConnectionPool(
        async_connection.AsyncPoolConfig(database_url=f"sqlite+aiosqlite:///{tmp_path / 'owned.db'}")
    )
    assert pool.owner_loop is None
    await pool.connect()
    try:
        assert pool.owner_loop is asyncio.get_running_loop()
    finally:
        await pool.close()
    assert pool.owner_loop is None


@pytest.mark.asyncio
async def test_closed_performance_aggregate_has_no_recent_page_limit():
    class Session:
        async def execute(self, query):
            assert query._limit_clause is None
            assert "count(" in str(query).lower()
            assert "sum(" in str(query).lower()
            return SimpleNamespace(one=lambda: (90000, 90000, 60000))

    assert await TradeRepository().closed_performance_counts(Session()) == (90000, 90000, 60000)


@pytest.mark.asyncio
async def test_sql_aggregate_separates_closed_rows_measured_outcomes_and_winners(tmp_path):
    from sqlalchemy import update
    from database.models import Base, Trade, TradeStatus

    pool = async_connection.AsyncConnectionPool(
        async_connection.AsyncPoolConfig(database_url=f"sqlite+aiosqlite:///{tmp_path / 'counts.db'}")
    )
    await pool.connect()
    try:
        async with pool._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with pool.session() as session:
            session.add_all(
                [
                    Trade(trade_id="winner", symbol="XAUUSD", side="BUY", status=TradeStatus.CLOSED, realized_pnl=10),
                    Trade(trade_id="loser", symbol="XAUUSD", side="SELL", status=TradeStatus.CLOSED, realized_pnl=-5),
                    Trade(trade_id="zero", symbol="XAUUSD", side="BUY", status=TradeStatus.CLOSED, realized_pnl=0),
                    Trade(trade_id="missing", symbol="XAUUSD", side="BUY", status=TradeStatus.CLOSED, realized_pnl=0),
                    Trade(
                        trade_id="infinite",
                        symbol="XAUUSD",
                        side="BUY",
                        status=TradeStatus.CLOSED,
                        realized_pnl=float("inf"),
                    ),
                    Trade(trade_id="open", symbol="XAUUSD", side="BUY", status=TradeStatus.OPEN, realized_pnl=50),
                ]
            )
            await session.flush()
            await session.execute(update(Trade).where(Trade.trade_id == "missing").values(realized_pnl=None))
        async with pool.session() as session:
            counts = await TradeRepository().closed_performance_counts(session)
        assert counts == (5, 3, 1), "unknown outcomes are not measured losses; open rows are not closed trades"
        stats = performance._compute_public_stats(_curve(), closed_trade_counts=counts)
        assert stats.total_trades == 5
        assert stats.win_rate is None
        assert "only 3" in stats.note
    finally:
        await pool.close()


def test_missing_pnl_does_not_become_a_measured_loss_in_the_pure_calculation():
    stats = performance._compute_public_stats(_curve(), closed_trade_pnls=[10, None, -5])
    assert stats.total_trades == 3
    assert stats.win_rate is None
    assert "only 2" in stats.note


def test_large_trade_total_is_independent_of_equity_intervals():
    stats = performance._compute_public_stats(_curve(), closed_trade_counts=(90000, 90000, 60000))
    assert stats.total_trades == 90000
    assert stats.equity_samples == 138
    assert stats.win_rate == 66.7
