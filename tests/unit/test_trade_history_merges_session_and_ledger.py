"""
Trade history must survive a restart: the broker session merged with the ledger.

Owner's report, 2026-10-08 (second wave): a closed trade showed on the landing
page's count but *nowhere* in the app — `GET /api/trading/trades` answered
`count: 0` after a restart while the `trades` table still held the row.

The cause: `_query_trades()` read ONLY the paper broker's session-local
`get_closed_trades()` list whenever the account was isolated (per-user paper),
never consulting the database. A restart emptied the session list, so the
history vanished even though the ledger row was committed. The DB path also
accepted a `symbol` filter but never applied it.

The fix merges both sources — deduplicated by trade id, the session object
winning, symbol filter on both paths, pagination applied after the merge —
so neither source can shadow the other.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

import api.trading as trading_mod
from api.trading import (
    _merge_trade_sources,
    _normalise_symbol_filter,
    _query_trades,
    _trade_identity,
    _trade_sort_key,
)

T0 = datetime(2026, 10, 8, 12, 0, tzinfo=UTC)


def _trade(tid: str, symbol: str = "XAUUSD", minutes_ago: int = 0, pnl: float = 1.0):
    """A minimal trade row — the merge only reads id/symbol/entry_time."""
    return SimpleNamespace(
        trade_id=tid,
        symbol=symbol,
        entry_time=T0 - timedelta(minutes=minutes_ago),
        realized_pnl=pnl,
    )


class _FakeBroker:
    def __init__(self, trades):
        self._trades = list(trades)

    async def get_closed_trades(self):
        return list(self._trades)


class _Resolution:
    def __init__(self, broker, isolated: bool):
        self.broker = broker
        self.isolated = isolated


def _install_db(monkeypatch, rows, recorder):
    """Point the DB branch at a fake pool + repository; record get_by_user kwargs."""
    import database.async_connection as async_conn
    import database.repositories.trade_repository as trade_repo_mod

    class _Repo:
        async def get_by_user(self, session, user_id, since=None, limit=200, symbol=None, offset=0):
            recorder.append(
                {"user_id": user_id, "symbol": symbol, "limit": limit, "offset": offset}
            )
            return list(rows)

    class _SessionCtx:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, *args):
            return False

    class _Pool:
        def session(self):
            return _SessionCtx()

    monkeypatch.setattr(async_conn, "_default_pool", _Pool())
    monkeypatch.setattr(trade_repo_mod, "TradeRepository", _Repo)


def _install_resolution(monkeypatch, broker, isolated=True):
    async def _resolve(user_id):
        return _Resolution(broker, isolated)

    monkeypatch.setattr(trading_mod, "_resolve_account", _resolve)


# ── The pure merge ────────────────────────────────────────────────────────────


class TestMerge:
    def test_session_and_db_rows_are_both_kept(self):
        merged = _merge_trade_sources([_trade("s1")], [_trade("d1")], None, 100, 0)
        assert {t.trade_id for t in merged} == {"s1", "d1"}

    def test_duplicate_ids_collapse_and_the_session_object_wins(self):
        session_row = _trade("same", pnl=99.0)
        db_row = _trade("same", pnl=-5.0)
        merged = _merge_trade_sources([session_row], [db_row], None, 100, 0)
        assert len(merged) == 1
        assert merged[0] is session_row

    def test_rows_sort_newest_first(self):
        merged = _merge_trade_sources(
            [_trade("old", minutes_ago=50)],
            [_trade("new", minutes_ago=1), _trade("mid", minutes_ago=20)],
            None,
            100,
            0,
        )
        assert [t.trade_id for t in merged] == ["new", "mid", "old"]

    def test_naive_and_aware_entry_times_sort_together(self):
        naive = SimpleNamespace(trade_id="naive", symbol="XAUUSD",
                                entry_time=datetime(2026, 10, 8, 11, 0))  # naive
        aware = _trade("aware", minutes_ago=30)  # aware, 11:30
        merged = _merge_trade_sources([naive], [aware], None, 100, 0)
        assert [t.trade_id for t in merged] == ["aware", "naive"]

    def test_symbol_filter_matches_either_source(self):
        rows = [_trade("a", "XAUUSD"), _trade("b", "EURUSD")]
        merged = _merge_trade_sources(rows[:1], rows[1:], "EURUSD", 100, 0)
        assert [t.trade_id for t in merged] == ["b"]

    def test_symbol_filter_normalises_slashes_and_case(self):
        assert _normalise_symbol_filter("xau/usd") == "XAUUSD"
        assert _normalise_symbol_filter(" eurusd ") == "EURUSD"
        assert _normalise_symbol_filter(None) is None

    def test_pagination_slices_after_the_merge(self):
        rows = [_trade(f"t{i}", minutes_ago=i) for i in range(5)]
        page = _merge_trade_sources(rows, [], None, 2, 1)
        assert [t.trade_id for t in page] == ["t1", "t2"]

    def test_empty_sources_merge_to_empty(self):
        assert _merge_trade_sources([], [], None, 100, 0) == []

    def test_identity_falls_back_to_the_row_id(self):
        row = SimpleNamespace(id=42, symbol="XAUUSD", entry_time=T0)
        assert _trade_identity(row) == "42"
        assert _trade_sort_key(row) == T0.timestamp()


# ── _query_trades: both sources are consulted ─────────────────────────────────


class TestQueryTrades:
    @pytest.mark.asyncio
    async def test_restart_keeps_history_the_session_lost(self, monkeypatch):
        """The regression: isolated account + empty session list must still
        return the ledger rows — previously this answered an empty page."""
        recorder: list = []
        _install_db(monkeypatch, [_trade("ledger-1")], recorder)
        _install_resolution(monkeypatch, _FakeBroker([]), isolated=True)

        rows = await _query_trades("user-1", None, 100, 0)

        assert [t.trade_id for t in rows] == ["ledger-1"]

    @pytest.mark.asyncio
    async def test_session_trades_are_merged_not_replaced(self, monkeypatch):
        recorder: list = []
        _install_db(monkeypatch, [_trade("ledger-1"), _trade("ledger-2")], recorder)
        _install_resolution(monkeypatch, _FakeBroker([_trade("live-1")]), isolated=True)

        rows = await _query_trades("user-1", None, 100, 0)

        assert {t.trade_id for t in rows} == {"ledger-1", "ledger-2", "live-1"}

    @pytest.mark.asyncio
    async def test_symbol_filter_reaches_both_paths(self, monkeypatch):
        recorder: list = []
        _install_db(
            monkeypatch,
            [_trade("db-eurusd", "EURUSD"), _trade("db-xauusd", "XAUUSD")],
            recorder,
        )
        _install_resolution(
            monkeypatch,
            _FakeBroker([_trade("sess-eurusd", "EURUSD"), _trade("sess-xauusd", "XAUUSD")]),
            isolated=True,
        )

        rows = await _query_trades("user-1", "eur/usd", 100, 0)

        assert {t.trade_id for t in rows} == {"db-eurusd", "sess-eurusd"}
        # The DB path must receive the filter too — the old code dropped it.
        assert recorder and recorder[0]["symbol"] == "EURUSD"

    @pytest.mark.asyncio
    async def test_db_failure_still_returns_session_trades(self, monkeypatch):
        import database.async_connection as async_conn

        monkeypatch.setattr(async_conn, "_default_pool", None)  # pool gone
        _install_resolution(monkeypatch, _FakeBroker([_trade("live-1")]), isolated=True)

        rows = await _query_trades("user-1", None, 100, 0)

        assert [t.trade_id for t in rows] == ["live-1"]

    @pytest.mark.asyncio
    async def test_session_failure_still_returns_ledger_trades(self, monkeypatch):
        class _BrokenBroker:
            async def get_closed_trades(self):
                raise RuntimeError("broker exploded")

        recorder: list = []
        _install_db(monkeypatch, [_trade("ledger-1")], recorder)
        _install_resolution(monkeypatch, _BrokenBroker(), isolated=True)

        rows = await _query_trades("user-1", None, 100, 0)

        assert [t.trade_id for t in rows] == ["ledger-1"]

    @pytest.mark.asyncio
    async def test_shared_broker_session_is_not_mixed_into_user_history(self, monkeypatch):
        """A non-isolated resolution is the deployment's shared account — its
        session list holds OTHER users' trades and must not be returned."""
        recorder: list = []
        _install_db(monkeypatch, [_trade("mine")], recorder)
        _install_resolution(monkeypatch, _FakeBroker([_trade("someone-elses")]), isolated=False)

        rows = await _query_trades("user-1", None, 100, 0)

        assert [t.trade_id for t in rows] == ["mine"]

    @pytest.mark.asyncio
    async def test_pagination_window_spans_both_sources(self, monkeypatch):
        # Ledger holds the two newest, the session the third — a pre-merge
        # slice of either source alone would return the wrong window.
        recorder: list = []
        _install_db(
            monkeypatch,
            [_trade("db-new", minutes_ago=1), _trade("db-newer", minutes_ago=0)],
            recorder,
        )
        _install_resolution(
            monkeypatch,
            _FakeBroker([_trade("sess-old", minutes_ago=2), _trade("sess-oldest", minutes_ago=3)]),
            isolated=True,
        )

        page = await _query_trades("user-1", None, 2, 1)

        # Newest-first: db-newer, db-new, sess-old, sess-oldest → window [1:3].
        assert [t.trade_id for t in page] == ["db-new", "sess-old"]
