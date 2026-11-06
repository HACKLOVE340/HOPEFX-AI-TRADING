"""
`GET /api/performance/account` counts the rows `/api/trading/trades` lists.

The route used to count only the live broker session's closed trades. The
trades route had already been fixed for the opposite complaint — "every restart
wiped the visible history even though the ledger row was safely committed"
(`api/trading.py::_query_trades`) — by merging the session book with the DB
ledger and de-duplicating. So after a restart the two surfaces disagreed about
the same account: the list showed the trades, the performance summary showed
zero.

Measured live in the dev stack (WP-04 evidence row): with three closed trades in
the ledger and none in the session, `/api/trading/trades?status=closed` returned
3 rows while `/api/performance/account` returned `total_trades: 0`.

These tests stub the two seams — the broker curve and the merged trade read — so
the counting rule is checked without a broker or a database.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import api.performance as performance
from api.auth import TokenPayload
from api.performance import _build_equity_points

T0 = datetime(2026, 10, 13, 8, 0, tzinfo=UTC)
START = 100_000.0


def _curve(points: int = 4) -> list:
    pairs = [(T0 + timedelta(minutes=i), START + i * 10.0) for i in range(points)]
    return _build_equity_points(pairs, START)


def _trade(trade_id: str, pnl: float, status: str = "closed") -> dict:
    """A row shaped like `api.trading._trade_to_dict`'s output."""
    return {
        "trade_id": trade_id,
        "id": trade_id,
        "symbol": "XAUUSD",
        "side": "buy",
        "quantity": 0.1,
        "realized_pnl": pnl,
        "status": status,
        "entry_time": T0.isoformat(),
        "exit_time": (T0 + timedelta(minutes=30)).isoformat(),
    }


def _seams(monkeypatch, points, merged_rows):
    async def fake_personal(_user_id):
        return points, []

    async def fake_owned(_user_id):
        return merged_rows

    monkeypatch.setattr(performance, "_personal_equity_and_trades", fake_personal)
    monkeypatch.setattr(performance, "_owned_trades", fake_owned)


async def _stats():
    return await performance.account_performance(TokenPayload(sub="u-1", role="trader"))


class TestTheSameRowsAsTheTradeList:
    async def test_ledger_trades_are_counted_after_a_restart(self, monkeypatch):
        # Session book empty (fresh process), ledger holds the history.
        _seams(
            monkeypatch,
            _curve(),
            [_trade("t1", 120.0), _trade("t2", -45.0), _trade("t3", 60.0)],
        )
        stats = await _stats()
        assert stats.total_trades == 3, (
            "The account summary stopped counting the ledger again — a restart "
            "must not erase the account's own record."
        )
        assert stats.win_rate == 66.7, "win rate must follow the merged rows"
        assert stats.equity_samples == 3

    async def test_open_trades_are_not_counted(self, monkeypatch):
        _seams(
            monkeypatch,
            _curve(),
            [_trade("t1", 10.0), _trade("t2", 5.0, status="open"), _trade("t3", -2.0, status="open")],
        )
        stats = await _stats()
        assert stats.total_trades == 1

    async def test_no_trades_means_no_win_rate(self, monkeypatch):
        _seams(monkeypatch, _curve(), [])
        stats = await _stats()
        assert stats.total_trades == 0
        assert stats.win_rate is None

    async def test_the_note_says_where_the_count_comes_from(self, monkeypatch):
        _seams(monkeypatch, _curve(), [_trade("t1", 1.0)])
        stats = await _stats()
        assert "/api/trading/trades" in stats.note
        assert "equity_samples" in stats.note


class TestNoCurveIsNotZeroDrawdown:
    async def test_trades_without_a_curve_still_report_their_count(self, monkeypatch):
        _seams(monkeypatch, [], [_trade("t1", 120.0), _trade("t2", -45.0)])
        stats = await _stats()
        assert stats.total_trades == 2
        assert stats.win_rate == 50.0
        assert stats.equity_samples == 0

    async def test_absent_curve_publishes_a_null_drawdown(self, monkeypatch):
        _seams(monkeypatch, [], [_trade("t1", 120.0)])
        stats = await _stats()
        assert stats.max_drawdown_pct is None, (
            "0.0% drawdown reads as a measurement of a flat account; there is no curve to measure."
        )
        assert "absent" in stats.note

    async def test_nothing_at_all_is_not_a_win_rate_of_zero(self, monkeypatch):
        _seams(monkeypatch, [], [])
        stats = await _stats()
        assert stats.total_trades == 0
        assert stats.win_rate is None
        assert stats.max_drawdown_pct is None
