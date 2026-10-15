# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Backtest ALL available symbols — the universe bridge, its validation, its truth.

Owner directive (2026-10-15): "Backtest must backtest ALL available symbols."

The platform trades a catalogue of symbols (api/trading.py `_SYMBOL_CATALOGUE`);
the multi-symbol engine fetches yfinance tickers. `UNIVERSE_TICKERS` is the
single bridge between the two vocabularies. These tests pin:

1. The bridge never drifts from the catalogue (either side growing a symbol
   the other does not know fails here, deliberately).
2. An explicit universe reaches the engine as (ticker, symbol, pip) tuples —
   including the full seventeen-symbol universe in one run.
3. Unknown symbols are a fast 400 that names the offender and lists the valid
   universe — the engine never runs.
4. Input normalisation: case and separators don't matter (xau/usd → XAUUSD).
5. The response tells per-symbol truth: symbols_ok vs symbols_failed — a
   symbol without fetchable history is reported, never silently substituted
   (the F-138 honesty rule, extended to the multi-symbol path).
6. The professional plan gate still guards the endpoint (superadmin bypasses,
   a free user gets 403 PLAN_LIMIT_EXCEEDED).
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit

URL = "/api/backtesting/multi-symbol"


def _client(role: str = "superadmin") -> TestClient:
    from api import backtesting as api_bt
    from api.auth import TokenPayload, get_current_user

    app = FastAPI()
    app.include_router(api_bt.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="u-1", role=role, two_factor_verified=True)
    return TestClient(app)


@pytest.fixture()
def fake_engine(monkeypatch):
    """Capture what the handler passes to the engine; return a canned report.

    The handler imports `run_backtest` from the engine module at call time, so
    patching the module attribute is enough — no network, no CSVs, no writes.
    """
    import backtesting.multi_symbol_backtest as msb

    calls: list[dict] = []

    def fake_run_backtest(**kwargs):
        calls.append(kwargs)
        syms = kwargs.get("symbols") or [("GC=F", "XAU/USD", 0.01)]
        symbols_out = [{"symbol": d, "n_trades": 10} for _, d, _ in syms]
        # One honest failure when the caller asked for the platinum symbol,
        # so the truthfulness assertions have something to bite on.
        for entry in symbols_out:
            if entry["symbol"] == "XPTUSD":
                entry.clear()
                entry.update({"symbol": "XPTUSD", "error": "Failed to fetch real OHLCV data", "n_trades": 0})
        ok = [s for s in symbols_out if "error" not in s]
        return {
            "run_at": "2026-10-15T00:00:00+00:00",
            "years": kwargs.get("years", 10),
            "oos_frac": kwargs.get("oos_frac", 0.3),
            "target_n": kwargs.get("target_n", 600),
            "extended": kwargs.get("extended", False),
            "n_symbols": len(ok),
            "symbols": symbols_out,
            "pooled": {
                "n_total_trades": 10 * len(ok),
                "pooled_sharpe": 1.2,
                "pooled_sharpe_se": 0.08,
                "sharpe_gate_passed": True,
                "sharpe_credible": True,
                "message": "ok",
            },
        }

    monkeypatch.setattr(msb, "run_backtest", fake_run_backtest)
    return calls


def test_catalogue_and_ticker_map_never_drift():
    """Every traded symbol has a feed mapping, and no mapping is orphaned."""
    from api.trading import _SYMBOL_CATALOGUE
    from backtesting.multi_symbol_backtest import UNIVERSE_TICKERS

    assert set(_SYMBOL_CATALOGUE) == set(UNIVERSE_TICKERS), (
        "the trading catalogue and the backtest universe map disagree — a new "
        "symbol must be backtestable (owner directive 2026-10-15) or the map "
        "must lose its orphan"
    )
    assert len(UNIVERSE_TICKERS) >= 17


def test_full_universe_reaches_the_engine(fake_engine):
    """The owner's sentence as a test: ALL available symbols, one run."""
    from api.trading import _SYMBOL_CATALOGUE
    from backtesting.multi_symbol_backtest import UNIVERSE_TICKERS

    universe = sorted(_SYMBOL_CATALOGUE)
    resp = _client().post(URL, json={"symbols": universe, "years": 5})
    assert resp.status_code == 201, resp.text
    assert len(fake_engine) == 1
    sent = fake_engine[0]["symbols"]
    assert [t[0] for t in sent] == [UNIVERSE_TICKERS[s] for s in universe]
    assert [t[1] for t in sent] == universe
    assert all(isinstance(t[2], float) and t[2] > 0 for t in sent)
    body = resp.json()
    assert body["n_symbols"] == len(universe) - 1  # XPTUSD "failed" in the fixture
    assert sorted(body["symbols_requested"]) == universe


def test_explicit_pair_maps_ticker_and_pip(fake_engine):
    resp = _client().post(URL, json={"symbols": ["XAUUSD", "EURUSD"], "years": 5})
    assert resp.status_code == 201, resp.text
    assert fake_engine[0]["symbols"] == [("GC=F", "XAUUSD", 0.01), ("EURUSD=X", "EURUSD", 0.0001)]
    assert fake_engine[0]["extended"] is False


def test_normalisation_case_and_separators(fake_engine):
    resp = _client().post(URL, json={"symbols": ["xau/usd", " btc-usd ", "XAUUSD"]})
    assert resp.status_code == 201, resp.text
    # deduplicated, order preserved, upper-cased
    assert [t[1] for t in fake_engine[0]["symbols"]] == ["XAUUSD", "BTCUSD"]


def test_unknown_symbol_is_a_fast_400_that_names_it(fake_engine):
    resp = _client().post(URL, json={"symbols": ["XAUUSD", "FOOUSD"]})
    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert "FOOUSD" in detail
    assert "XAUUSD" in detail  # the valid universe is listed
    assert fake_engine == []  # the engine never ran


def test_empty_symbols_after_normalisation_is_a_400(fake_engine):
    resp = _client().post(URL, json={"symbols": ["  ", "//"]})
    assert resp.status_code == 400
    assert fake_engine == []


def test_per_symbol_truth_ok_vs_failed(fake_engine):
    resp = _client().post(URL, json={"symbols": ["XAUUSD", "XPTUSD"]})
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["symbols_ok"] == ["XAUUSD"]
    assert body["symbols_failed"] == ["XPTUSD"]
    assert body["symbols_requested"] == ["XAUUSD", "XPTUSD"]


def test_default_mode_unchanged(fake_engine):
    resp = _client().post(URL, json={})
    assert resp.status_code == 201, resp.text
    assert fake_engine[0]["symbols"] is None  # engine picks its own default set


def test_plan_gate_still_guards_the_endpoint(fake_engine):
    """A free (non-admin) user gets the honest 403, not a silent pass."""
    resp = _client(role="trader").post(URL, json={"symbols": ["XAUUSD"]})
    assert resp.status_code == 403
    assert fake_engine == []


# ── Engine regressions found live 2026-10-15 while wiring the universe ──────


def test_cost_summary_contract_has_the_keys_the_engine_reads():
    """backtest_symbol derives USD from bps keys — pin that they exist."""
    from backtesting.transaction_costs import get_tc_model

    summary = get_tc_model().cost_summary(entry_price=2000.0, ticker="GC=F")
    for key in ("round_trip_spread_bps", "commission_bps", "total_cost_pct"):
        assert key in summary, f"cost_summary lost {key} — the TC log line would KeyError"


def test_completed_symbol_survives_the_tc_log_line(monkeypatch, tmp_path):
    """Bug #1 regression: a symbol whose backtest COMPLETES used to die on the
    TC-breakdown log line (KeyError 'round_trip_spread_usd' — a key that never
    existed), so every successful symbol was recorded as a failure."""
    import backtesting.multi_symbol_backtest as msb

    monkeypatch.setattr(msb, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(msb, "fetch_ohlcv", lambda ticker, years, smoke=False: msb._synthetic_ohlcv_smoke(ticker))

    report = msb.run_backtest(
        years=3,
        oos_frac=0.4,
        target_n=10,
        smoke=True,
        symbols=[("GC=F", "XAUUSD", 0.01), ("EURUSD=X", "EURUSD", 0.0001)],
    )
    ok = [r for r in report["symbols"] if "error" not in r]
    assert len(ok) == 2, f"completed symbols must not be recorded as errors: {report['symbols']}"
    assert report["n_symbols"] == 2


def test_all_symbols_failing_returns_an_honest_report_not_a_crash(monkeypatch, tmp_path):
    """Bug #2 regression: with every symbol failed, pooled Sharpe SE is None
    (F-47: unmeasured, never 0.0) and the summary log line used to format it
    with :.3f — TypeError, handler 500. The honest report must come back."""
    import backtesting.multi_symbol_backtest as msb

    monkeypatch.setattr(msb, "RESULTS_DIR", tmp_path)

    def boom(ticker, years, smoke=False):
        raise RuntimeError("Failed to fetch real OHLCV data (test)")

    monkeypatch.setattr(msb, "fetch_ohlcv", boom)

    report = msb.run_backtest(
        years=3,
        oos_frac=0.4,
        target_n=100,
        smoke=False,
        symbols=[("GC=F", "XAUUSD", 0.01), ("EURUSD=X", "EURUSD", 0.0001)],
    )
    assert report["n_symbols"] == 0
    assert all("error" in r for r in report["symbols"])
    assert report["pooled"]["pooled_sharpe_se"] is None
    assert report["pooled"]["sharpe_gate_passed"] is False
