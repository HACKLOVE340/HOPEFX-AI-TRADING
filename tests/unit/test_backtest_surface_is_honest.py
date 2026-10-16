"""The backtest surface: it reads the data this deployment has, and a run that could not
happen is a refusal — not a `201 Created` full of zeros.

Found live on 2026-10-14 while building the `/backtest` page, and each of the four defects
hid the one behind it:

1. `POST /api/backtesting/run` answered **201** with `final_equity = initial_capital` and
   `total_return_pct` / `max_drawdown_pct` / `sharpe_ratio` / `win_rate_pct` all `0.0` for a
   run that never happened, under `status: "error"`. A caller reading the metrics saw a
   flat, zero-drawdown result.
2. The message it carried said "Available local data: XAUUSD (2005–present)" while the
   module's own CSV loader demanded a `timestamp` column and every shipped file says
   `date` (XAUUSD_2Y) or `Date` (XAUUSD_40Y/50Y/5Y) — so no local dataset could load.
3. `_load_strategy` built strategies with `cls(**params)`, which no class in
   `strategies/` accepts: all fourteen advertised names raised
   `TypeError: __init__() missing 1 required positional argument: 'config'`.
4. A constructed `BaseStrategy` is not the callable the engine drives; the adapter that
   bridges them (`BacktestStrategyAdapter`) already existed and was already wired in
   `api/advanced_trading.py`.

These tests hold the repaired path in place, in the order the defects were hiding.
"""

from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path

import pandas as pd
import pytest
from fastapi import HTTPException

from api import backtesting as bt
from api.auth import TokenPayload

REPO = Path(__file__).resolve().parents[2]
USER = TokenPayload(sub="analyst-1", role="superadmin", exp=9_999_999_999)


class _EmptyTicker:
    def history(self, **_kw):
        return pd.DataFrame()


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """yfinance is tried before the local CSVs. Stub it so a run is deterministic and
    offline — the point of these tests is the local path, not the internet."""
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=lambda _s: _EmptyTicker()))


# ── 1. the data this deployment ships ─────────────────────────────────────────


def test_every_shipped_xauusd_csv_reads_through_the_loader():
    """Each file, not just the one the frequency map happens to resolve to."""
    names = ["XAUUSD_2Y.csv", "XAUUSD_5Y.csv", "XAUUSD_40Y.csv", "XAUUSD_50Y.csv"]
    for name in names:
        path = REPO / "data" / name
        assert path.exists(), f"{name} is shipped but missing"
        df = bt._read_ohlcv_csv(path)
        assert len(df) >= 10, f"{name}: {len(df)} bars"
        assert list(df.columns) == ["open", "high", "low", "close", "volume"], name
        assert str(df.index.tz) == "UTC", name
        assert df.index.is_monotonic_increasing, name


def test_the_two_date_column_spellings_are_both_accepted(tmp_path):
    """`date` and `Date` are both in this repo's own data/ — the loader used to accept
    neither, because it asked for a third spelling."""
    for header in ("date", "Date", "timestamp", "Datetime"):
        p = tmp_path / f"{header}.csv"
        p.write_text(
            f"{header},open,high,low,close,volume\n"
            "2022-01-03,1800,1810,1795,1805,100\n"
            "2022-01-04,1805,1815,1800,1810,120\n"
        )
        df = bt._read_ohlcv_csv(p)
        assert len(df) == 2, header
        assert df["close"].iloc[0] == 1805.0, header


def test_a_file_with_no_date_column_is_refused_by_name(tmp_path):
    p = tmp_path / "NO_DATES.csv"
    p.write_text("open,high,low,close,volume\n1,2,0.5,1.5,10\n")
    with pytest.raises(ValueError) as exc:
        bt._read_ohlcv_csv(p)
    assert "NO_DATES.csv" in str(exc.value)
    assert "no date column" in str(exc.value)


def test_a_price_only_export_does_not_invent_zero_volume(tmp_path):
    p = tmp_path / "PRICE_ONLY.csv"
    p.write_text("date,open,high,low,close\n2022-01-03,1800,1810,1795,1805\n2022-01-04,1805,1815,1800,1810\n")
    df = bt._read_ohlcv_csv(p)
    assert df["volume"].isna().all(), "an absent volume is absent, not 0"


def test_fetch_ohlcv_serves_the_local_history_offline():
    df = bt._fetch_ohlcv("XAUUSD", "2022-01-03", "2022-12-31", "1d")
    assert len(df) >= 200, len(df)


def test_a_symbol_with_no_local_history_is_never_served_another_instrument():
    """The frequency map was symbol-independent — `{"1d": ["XAU_USD_D", "XAUUSD_40Y", …]}`
    — so a EURUSD request was answered with gold bars, and the read failure hid it."""
    with pytest.raises(bt.BacktestDataUnavailable):
        bt._fetch_ohlcv("EURUSD", "2022-01-03", "2022-12-31", "1d")
    gold = bt._fetch_ohlcv("XAUUSD", "2022-01-03", "2022-12-31", "1d")
    first_close = float(gold["close"].iloc[0])
    assert 1_000 < first_close < 3_000, f"{first_close} is not gold in 2022"


def test_the_refusal_names_files_rather_than_asserting_availability():
    with pytest.raises(bt.BacktestDataUnavailable) as exc:
        bt._fetch_ohlcv("EURUSD", "2022-01-03", "2022-12-31", "1d")
    msg = str(exc.value)
    assert "EURUSD" in msg and "Local CSVs present:" in msg
    # every CSV it names must actually be readable by the loader
    for stem in ("XAUUSD_40Y", "XAUUSD_5Y", "XAUUSD_2Y"):
        assert stem in msg, msg
        assert len(bt._read_ohlcv_csv(REPO / "data" / f"{stem}.csv")) >= 10


# ── 2. every advertised strategy can be built ─────────────────────────────────


def test_every_advertised_strategy_builds():
    """The endpoint advertised fourteen names and could build none of them."""
    listed = asyncio.run(bt.list_strategies(USER))["strategies"]
    assert len(listed) >= 10, listed
    for name in listed:
        strategy = bt._load_strategy(name, None, symbol="XAUUSD", timeframe="1d")
        assert hasattr(strategy, "generate_signal"), name


def test_an_unknown_strategy_says_what_is_available():
    with pytest.raises(ValueError) as exc:
        bt._load_strategy("NoSuchStrategy", None, symbol="XAUUSD", timeframe="1d")
    assert "NoSuchStrategy" in str(exc.value)


# ── 3. a run that cannot happen is a refusal ──────────────────────────────────


def _request(**kw):
    base = dict(
        strategy="bollinger",
        symbol="XAUUSD",
        start_date="2022-01-03",
        end_date="2022-12-31",
        initial_capital=10_000.0,
    )
    base.update(kw)
    return bt.BacktestRequest(**base)


def _route_exc(monkeypatch, raiser) -> HTTPException:
    async def _boom(_req):
        raise raiser()

    monkeypatch.setattr(bt, "_run_backtest", _boom)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(bt.run_backtest(_request(), USER))
    return exc.value


@pytest.fixture
def persisted(monkeypatch):
    seen: list = []
    monkeypatch.setattr(bt, "_persist_result", lambda *a, **k: seen.append((a, k)))
    return seen


def test_no_data_is_a_422_that_carries_no_metrics(monkeypatch, persisted):
    exc = _route_exc(monkeypatch, lambda: bt.BacktestDataUnavailable("No data for XAUUSD 2022→2023."))
    assert exc.status_code == 422, exc.status_code
    assert exc.detail["error"] == "backtest_data_unavailable"
    assert exc.detail["symbol"] == "XAUUSD"
    assert exc.detail["remedy"], "a refusal without a remedy is a wall"
    for fabricated in ("final_equity", "total_return_pct", "sharpe_ratio", "win_rate_pct"):
        assert fabricated not in exc.detail, f"{fabricated} has no business on a refusal"
    assert persisted == [], "a run that did not happen must not be persisted"


def test_a_strategy_that_raised_on_every_bar_is_not_a_flat_result(monkeypatch, persisted):
    exc = _route_exc(monkeypatch, lambda: bt.StrategyRaised("'x' raised on every bar. First error: boom"))
    assert exc.status_code == 422
    assert exc.detail["error"] == "strategy_raised"
    assert "boom" in exc.detail["message"], "the first real error must reach the caller"
    assert persisted == []


def test_an_invalid_request_is_distinguishable_from_missing_data(monkeypatch, persisted):
    exc = _route_exc(monkeypatch, lambda: ValueError("Unknown strategy 'zzz'"))
    assert exc.status_code == 422
    assert exc.detail["error"] == "invalid_backtest_request"
    assert persisted == []


def test_an_engine_fault_is_a_500_not_a_result(monkeypatch, persisted):
    exc = _route_exc(monkeypatch, lambda: RuntimeError("engine exploded"))
    assert exc.status_code == 500, exc.status_code
    assert exc.detail["error"] == "backtest_failed"
    assert "final_equity" not in exc.detail
    assert persisted == []


# ── 4. and a run that can happen returns real numbers ─────────────────────────


def test_a_real_run_on_the_shipped_history_returns_trades():
    result = asyncio.run(bt.run_backtest(_request(strategy="bollinger"), USER))
    assert result.status == "completed", result.error
    assert result.symbol == "XAUUSD"
    assert result.total_trades > 0, "a year of daily gold bars produced no trades at all"
    assert result.final_equity > 0
    assert result.created_at
    # The metrics are not the old fabricated constants: with trades, the equity moved.
    assert result.final_equity != result.initial_capital or result.total_trades == 0
    # Same request, same data, same numbers — a deterministic engine, not a sampled one.
    again = asyncio.run(bt.run_backtest(_request(strategy="bollinger"), USER))
    assert (again.total_trades, again.total_return_pct) == (result.total_trades, result.total_return_pct)


# ── 5. zero signals is not zero performance ───────────────────────────────────


def test_a_run_with_no_signals_says_so_instead_of_printing_0_00_percent():
    """`its8os` produced no signals at all on 2022–2025 daily gold (measured
    2026-10-16). The email this defends against is the one that reads
    `completed / 0.00% / 0 trades` and concludes the strategy is flat — the
    run is the ABSENCE of decisions and must carry a note saying so."""
    result = asyncio.run(bt.run_backtest(_request(strategy="its8os", end_date="2025-01-01"), USER))
    assert result.status == "completed"
    assert result.total_trades == 0
    assert result.signals == 0
    assert result.notice, "a zero-signal run must carry a notice"
    assert "no_signals" in result.notice
    assert "its8os" in result.notice


def test_a_run_that_did_act_carries_its_signal_count_and_no_notice():
    result = asyncio.run(bt.run_backtest(_request(strategy="bollinger"), USER))
    assert result.total_trades > 0
    assert result.signals > 0, "a run with trades must report the decisions behind them"
    assert result.notice is None


def test_ma_crossover_trades_the_shipped_history_after_the_dead_lock_fix():
    """The regression at the API surface: this returned 0 trades / 0.00% / no
    notice before the confirmation window existed (see
    tests/unit/test_ma_crossover_fires_on_real_history.py)."""
    result = asyncio.run(
        bt.run_backtest(
            _request(strategy="MovingAverageCrossover", start_date="2022-01-01", end_date="2025-01-01"),
            USER,
        )
    )
    assert result.status == "completed", result.error
    assert result.total_trades > 0, "MA crossover must be able to trade real history"
    assert result.notice is None
    assert result.sharpe_ratio != 0.0 or result.max_drawdown_pct != 0.0, (
        "a run with trades cannot have both a flat Sharpe and zero drawdown"
    )
