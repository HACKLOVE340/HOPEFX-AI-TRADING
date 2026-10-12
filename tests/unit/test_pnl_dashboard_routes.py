"""Route-level tests for api/pnl_dashboard.py against a live-shaped engine.

The helper tests in test_pnl_dashboard.py cover the arithmetic. These cover the
endpoints themselves: the summary, the curves, the trade log with its filters,
open positions with and without a tick, the CSV and JSON export, and the
DB-fallback path taken when no engine is running.

Every fill here is shaped like a real engine fill (see _fill_history in
core/hopefx_engine.py). No prices are invented: each figure is derived from the
fake fills the test supplies.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user


def _fill(i: int, *, symbol: str = "XAUUSD", direction: str = "long", pnl: float = 0.0):
    base = datetime(2026, 10, 1, tzinfo=UTC)
    return SimpleNamespace(
        fill_id=f"F{i}",
        order_id=f"O{i}",
        signal_id=f"S{i}",
        symbol=symbol,
        direction=direction,
        quantity=1.0,
        fill_price=2000.0 + i,
        expected_price=2000.0 + i - 0.5,
        slippage_bps=1.5,
        broker="paper",
        latency_ms=12.0,
        filled_at=base + timedelta(minutes=i),
        lineage_id=f"L{i}",
        pnl=pnl,
    )


def _engine(fills=None, open_positions=None, pnls=None, current_equity=10_500.0):
    post = SimpleNamespace(
        _trade_pnls=pnls or {},
        rolling_stats=lambda: {"win_rate": 0.6},
    )
    return SimpleNamespace(
        _user_id="test-user",
        _fill_history=fills or [],
        _starting_equity=10_000.0,
        _current_equity=current_equity,
        _open_positions=open_positions or {},
        _post_analyzer=post,
    )


@pytest.fixture()
def client():
    from api.pnl_dashboard import router

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="test-user")
    return TestClient(app, raise_server_exceptions=False)


def _with_engine(engine):
    """Point the module's engine accessor at ``engine`` for one request."""
    state = MagicMock()
    state.hopefx_engine = engine
    return patch("core.app_state.app_state", state)


# ── Summary ──────────────────────────────────────────────────────────────────


def test_summary_uses_engine_fills_and_pnl(client):
    fills = [_fill(i) for i in range(3)]
    engine = _engine(fills, pnls={"F0": 100.0, "F1": -20.0, "F2": 50.0}, current_equity=10_130.0)
    with _with_engine(engine):
        r = client.get("/api/pnl/summary")
    assert r.status_code == 200
    body = r.json()
    assert body["total_fills"] == 3
    assert body["equity"] == pytest.approx(10_130.0)
    assert body["total_return_pct"] == pytest.approx(1.3)
    assert body["open_positions"] == 0
    assert body["win_rate"] is None  # below _MIN_FILLS_FOR_SHARPE: no misleading stat
    assert body["avg_slippage_bps"] == pytest.approx(1.5)
    assert "Live data" in body["note"]


def test_summary_reports_win_rate_once_enough_fills(client):
    from api.pnl_dashboard import _MIN_FILLS_FOR_SHARPE

    fills = [_fill(i) for i in range(_MIN_FILLS_FOR_SHARPE)]
    engine = _engine(fills)
    with _with_engine(engine):
        body = client.get("/api/pnl/summary").json()
    assert body["win_rate"] == pytest.approx(60.0)
    assert body["note"] == "Live data. All metrics computed from real fills."


def test_summary_with_no_fills_is_marked_empty_not_fabricated(client):
    with _with_engine(_engine()):
        body = client.get("/api/pnl/summary").json()
    assert body["total_fills"] == 0
    assert body["last_fill_at"] is None
    assert body["avg_latency_ms"] == 0
    assert body["data_quality"] == "empty"
    assert body["data_quality_reasons"] == ["no_fills"]


# ── Curves ───────────────────────────────────────────────────────────────────


def test_equity_curve_one_point_per_fill(client):
    fills = [_fill(i) for i in range(4)]
    engine = _engine(fills, pnls={f.fill_id: 10.0 for f in fills})
    with _with_engine(engine):
        points = client.get("/api/pnl/equity-curve").json()
    assert len(points) == 4
    assert points[-1]["value"] == pytest.approx(10_040.0)


def test_equity_curve_empty_without_engine(client):
    with _with_engine(None):
        assert client.get("/api/pnl/equity-curve").json() == []


def test_drawdown_curve_reports_drop_from_peak(client):
    fills = [_fill(0), _fill(1), _fill(2)]
    engine = _engine(fills, pnls={"F0": 1000.0, "F1": -500.0, "F2": 0.0})
    with _with_engine(engine):
        points = client.get("/api/pnl/drawdown-curve").json()
    assert len(points) == 3
    assert points[0]["drawdown_pct"] == pytest.approx(0.0)
    # Peak 11000, trough 10500 -> 4.545...%
    assert points[1]["drawdown_pct"] == pytest.approx(500.0 / 11_000.0 * 100.0, rel=1e-3)


def test_drawdown_curve_empty_without_engine(client):
    with _with_engine(None):
        assert client.get("/api/pnl/drawdown-curve").json() == []


# ── Trade log ────────────────────────────────────────────────────────────────


def test_trade_log_is_newest_first_and_paginated(client):
    fills = [_fill(i) for i in range(5)]
    with _with_engine(_engine(fills)):
        page = client.get("/api/pnl/trade-log", params={"limit": 2, "offset": 1}).json()
    assert [row["fill_id"] for row in page] == ["F3", "F2"]
    assert page[0]["filled_at"].startswith("2026-10-01T00:03")


def test_trade_log_filters_by_symbol_and_direction(client):
    fills = [
        _fill(0, symbol="XAUUSD", direction="long"),
        _fill(1, symbol="EURUSD", direction="short"),
        _fill(2, symbol="xauusd", direction="short"),
    ]
    with _with_engine(_engine(fills)):
        by_symbol = client.get("/api/pnl/trade-log", params={"symbol": "xauusd"}).json()
        by_dir = client.get("/api/pnl/trade-log", params={"direction": "SHORT"}).json()
    assert {row["fill_id"] for row in by_symbol} == {"F0", "F2"}
    assert {row["fill_id"] for row in by_dir} == {"F1", "F2"}


def test_trade_log_rejects_out_of_range_limit(client):
    with _with_engine(_engine()):
        assert client.get("/api/pnl/trade-log", params={"limit": 0}).status_code == 422


# ── Open positions ───────────────────────────────────────────────────────────


def test_open_positions_empty_without_engine(client):
    with _with_engine(None):
        assert client.get("/api/pnl/open-positions").json() == []


def test_open_positions_without_tick_leaves_unrealised_unset(client):
    pos = SimpleNamespace(
        entry_price=2000.0,
        lots=2.0,
        side="long",
        opened_at=datetime(2026, 10, 1, tzinfo=UTC),
        stop_loss=1990.0,
        take_profit=0,
    )
    engine = _engine(open_positions={"XAUUSD": pos})
    with (
        _with_engine(engine),
        patch("data_layer.orchestrator.orchestrator.get_latest_tick", return_value=None),
    ):
        rows = client.get("/api/pnl/open-positions").json()
    assert len(rows) == 1
    assert rows[0]["unrealised_pnl"] is None
    assert rows[0]["current_price"] is None
    assert rows[0]["take_profit"] is None  # 0 means unset, not a price


def test_open_positions_computes_unrealised_from_live_tick(client):
    pos = SimpleNamespace(
        entry_price=2000.0,
        quantity=3.0,
        direction="short",
        opened_at="2026-10-01",
    )
    tick = SimpleNamespace(mid=1990.0)
    engine = _engine(open_positions={"XAUUSD": pos})
    with (
        _with_engine(engine),
        patch("data_layer.orchestrator.orchestrator.get_latest_tick", return_value=tick),
    ):
        rows = client.get("/api/pnl/open-positions").json()
    # Short: (entry - current) * qty = (2000 - 1990) * 3
    assert rows[0]["unrealised_pnl"] == pytest.approx(30.0)
    assert rows[0]["current_price"] == pytest.approx(1990.0)
    assert rows[0]["opened_at"] == "2026-10-01"


# ── Export ───────────────────────────────────────────────────────────────────


def test_export_csv_has_header_and_one_row_per_fill(client):
    fills = [_fill(0), _fill(1)]
    with _with_engine(_engine(fills, pnls={"F0": 5.0})):
        r = client.get("/api/pnl/export", params={"format": "csv"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment; filename=pnl_export.csv" in r.headers["content-disposition"]
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("fill_id,symbol,direction")
    assert len(lines) == 3


def test_export_json_wraps_fills_with_total(client):
    fills = [_fill(0), _fill(1), _fill(2)]
    with _with_engine(_engine(fills)):
        body = client.get("/api/pnl/export", params={"format": "json"}).json()
    assert body["total"] == 3
    assert body["fills"][0]["fill_id"] == "F0"


def test_export_without_engine_is_empty(client):
    with _with_engine(None):
        body = client.get("/api/pnl/export", params={"format": "json"}).json()
    assert body == {"fills": [], "total": 0}


# ── DB fallback (no engine running) ──────────────────────────────────────────


def test_summary_falls_back_to_db_when_engine_absent(client):
    from api.pnl_dashboard import PnLSummary

    sentinel = PnLSummary(
        equity=10_000.0,
        starting_equity=10_000.0,
        total_return_pct=0.0,
        total_fills=0,
        open_positions=0,
        win_rate=None,
        sharpe_ratio=None,
        max_drawdown_pct=0.0,
        current_drawdown_pct=0.0,
        avg_slippage_bps=0.0,
        avg_latency_ms=0.0,
        last_fill_at=None,
        note="db",
    )
    with (
        _with_engine(None),
        patch("api.pnl_dashboard._pnl_summary_from_db", return_value=sentinel) as db,
    ):
        body = client.get("/api/pnl/summary").json()
    db.assert_awaited_once_with("test-user")
    assert body["note"] == "db"


def test_trade_log_falls_back_to_db_when_engine_absent(client):
    with (
        _with_engine(None),
        patch("api.pnl_dashboard._trade_log_from_db", return_value=[]) as db,
    ):
        assert client.get("/api/pnl/trade-log").json() == []
    db.assert_called_once_with("test-user", limit=100, offset=0, symbol=None, direction=None)


# ── DB fallback, exercised through the real TradeRepository ───────────────────
#
# These use the real repository class and a fake async session, so they fail
# when the repository call is wrong. Stubbing the repository would hide that.


class _FakeScalars:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return list(self._rows)


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return _FakeScalars(self._rows)


class _FakeSession:
    def __init__(self, rows):
        self._rows = rows
        self.statements = []

    async def execute(self, stmt):
        self.statements.append(stmt)
        return _FakeResult(self._rows)


class _FakePool:
    def __init__(self, rows):
        self.session_obj = _FakeSession(rows)

    def session(self):
        from contextlib import asynccontextmanager

        @asynccontextmanager
        async def _cm():
            yield self.session_obj

        return _cm()


def _trade(i: int, *, pnl: float, side: str = "long"):
    base = datetime(2026, 10, 1, tzinfo=UTC)
    return SimpleNamespace(
        trade_id=f"T{i}",
        client_order_id=f"C{i}",
        symbol="XAUUSD",
        side=side,
        entry_quantity=1.0,
        entry_price=2000.0,
        exit_price=2000.0 + pnl,
        realized_pnl=pnl,
        entry_time=base + timedelta(minutes=i),
        exit_time=base + timedelta(minutes=i + 1),
    )


def test_trade_log_serves_closed_db_trades_when_engine_offline(client):
    """Regression: the offline DB log must use the authenticated user's query.

    The old call constructed the repository with a session and passed unsupported
    arguments to ``get_by_user``. The exception was swallowed, so history
    disappeared whenever the engine was offline. The repair uses the stateless
    repository's ``get_by_user(session, user_id=...)`` contract and then applies
    the closed-trade filter.
    """
    rows = [_trade(0, pnl=10.0), _trade(1, pnl=-5.0)]
    pool = _FakePool(rows)
    with (
        _with_engine(None),
        patch("database.async_connection._default_pool", pool),
    ):
        log = client.get("/api/pnl/trade-log").json()
    assert [row["fill_id"] for row in log] == ["T0", "T1"]
    assert all(row["broker"] == "db" for row in log)
    assert log[0]["fill_price"] == pytest.approx(2010.0)
    assert len(pool.session_obj.statements) == 1


def test_trade_log_db_direction_filter_applies_to_side(client):
    rows = [_trade(0, pnl=10.0, side="long"), _trade(1, pnl=-5.0, side="short")]
    with (
        _with_engine(None),
        patch("database.async_connection._default_pool", _FakePool(rows)),
    ):
        log = client.get("/api/pnl/trade-log", params={"direction": "short"}).json()
    assert [row["fill_id"] for row in log] == ["T1"]


def test_summary_from_db_computes_from_closed_trades(client):
    rows = [_trade(0, pnl=100.0), _trade(1, pnl=-50.0), _trade(2, pnl=150.0)]
    with (
        _with_engine(None),
        patch("database.async_connection._default_pool", _FakePool(rows)),
    ):
        body = client.get("/api/pnl/summary").json()
    assert body["total_fills"] == 3
    assert body["equity"] == pytest.approx(10_200.0)
    assert body["note"] == "Engine offline. Stats from 3 closed DB trades."
    assert body["last_fill_at"] is not None


def test_summary_from_db_reports_unavailable_pool_honestly(client):
    with (
        _with_engine(None),
        patch("database.async_connection._default_pool", None),
    ):
        body = client.get("/api/pnl/summary").json()
    assert body["total_fills"] == 0
    assert body["note"] == "Engine not started and DB unavailable."
    assert body["data_quality"] == "unavailable"
    assert body["data_quality_reasons"] == ["database_unavailable"]


def test_summary_from_db_distinguishes_empty_from_unavailable(client):
    with (
        _with_engine(None),
        patch("database.async_connection._default_pool", _FakePool([])),
    ):
        body = client.get("/api/pnl/summary").json()
    assert body["total_fills"] == 0
    assert body["data_quality"] == "empty"
    assert body["data_quality_reasons"] == ["no_closed_trades"]
