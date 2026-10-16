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
    with :.3f — TypeError, handler 500. The honest report must come back.

    Since the 2026-10-16 long-history directive the fetch path is
    `fetch_symbol_ohlcv`, and a symbol with no committed bars and no reachable
    provider runs on LABELLED model history instead of failing. So "every symbol
    failed" is now specifically the case where even that is refused —
    `allow_generated=False`, the mode a promotion path uses. The symbols below are
    both provider-only (no committed file), so with generated history off and the
    provider stubbed down, nothing can serve them and the honest report is the only
    possible answer.
    """
    import backtesting.multi_symbol_backtest as msb
    from backtesting import symbol_history

    monkeypatch.setattr(msb, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(symbol_history, "_fetch_provider", lambda *a, **k: None)
    symbol_history.reset_provider_state()

    report = msb.run_backtest(
        years=3,
        oos_frac=0.4,
        target_n=100,
        smoke=False,
        symbols=[("EURUSD=X", "EURUSD", 0.0001), ("GBPUSD=X", "GBPUSD", 0.0001)],
        allow_generated=False,
    )
    assert report["n_symbols"] == 0
    assert all("error" in r for r in report["symbols"])
    assert report["pooled"]["pooled_sharpe_se"] is None
    assert report["pooled"]["sharpe_gate_passed"] is False
    assert report["history"]["evidence_eligible"] is False
    symbol_history.reset_provider_state()


class TestLongHistoryReachesTheEngine:
    """Owner directive (2026-10-16): every symbol, long history, and the label.

    The measurement behind these tests, live: a run over the platform's symbols
    reported `symbols_ok: 1` because only gold had committed bars and the provider is
    unreachable from this host. What must not replace that failure is a silent
    substitution — so every assertion here is about a label coming back with the bars.
    """

    def test_gold_comes_from_the_committed_file_and_is_measured(self, monkeypatch):
        import backtesting.multi_symbol_backtest as msb
        from backtesting import symbol_history

        monkeypatch.setattr(symbol_history, "_fetch_provider", lambda *a, **k: None)
        # 100 years asked for, 58 held: the whole committed file comes back.
        frame, provenance = msb.fetch_symbol_ohlcv("XAUUSD", "GC=F", 100)
        assert provenance["kind"] == "repo_csv"
        assert provenance["synthetic"] is False
        assert provenance["source"] == "data/XAUUSD_50Y.csv"
        assert provenance["years"] >= 55
        assert len(frame) >= 15_000
        assert frame.index.is_monotonic_increasing
        assert frame["close"].iloc[-1] > 0

    def test_a_fifty_year_request_is_served_for_a_symbol_with_no_committed_bars(self, monkeypatch):
        """EUR/USD has no CSV in this repository; it must still answer over decades."""
        import backtesting.multi_symbol_backtest as msb
        from backtesting import symbol_history

        monkeypatch.setattr(symbol_history, "_fetch_provider", lambda *a, **k: None)
        frame, provenance = msb.fetch_symbol_ohlcv("EURUSD", "EURUSD=X", 50)
        assert provenance["kind"] == "generated"
        assert provenance["synthetic"] is True
        assert provenance["years"] >= 48, provenance
        assert provenance["start"].startswith("19"), provenance
        assert "MODEL, not market" in provenance["detail"]
        assert len(frame) >= 12_000

    def test_the_model_is_refused_when_the_caller_asks_for_measured_history(self, monkeypatch):
        import backtesting.multi_symbol_backtest as msb
        from backtesting import symbol_history

        monkeypatch.setattr(symbol_history, "_fetch_provider", lambda *a, **k: None)
        with pytest.raises(RuntimeError) as excinfo:
            msb.fetch_symbol_ohlcv("EURUSD", "EURUSD=X", 5, allow_generated=False)
        assert "no usable history" in str(excinfo.value)

    def test_a_free_text_label_still_uses_the_ticker_path(self, monkeypatch):
        """A display name the platform does not know keeps the old semantics — and
        `None` provenance says out loud that this module cannot vouch for it."""
        import pandas as pd

        import backtesting.multi_symbol_backtest as msb

        frame = pd.DataFrame(
            {"open": [1.0], "high": [1.1], "low": [0.9], "close": [1.05], "volume": [1]},
            index=pd.to_datetime(["2024-01-02"]),
        )
        monkeypatch.setattr(msb, "fetch_ohlcv", lambda ticker, years, smoke=False: frame)
        got, provenance = msb.fetch_symbol_ohlcv("MYSTERY INDEX", "MYST=Y", 5)
        assert provenance is None
        assert got.equals(frame)

    def test_an_alias_label_resolves_to_its_instrument(self, monkeypatch):
        """`SYMBOLS_EXTENDED` carries labels like "Silver" and "Crude Oil"."""
        import backtesting.multi_symbol_backtest as msb
        from backtesting import symbol_history

        monkeypatch.setattr(symbol_history, "_fetch_provider", lambda *a, **k: None)
        _frame, silver = msb.fetch_symbol_ohlcv("Silver", "SI=F", 20)
        assert silver["symbol"] == "XAGUSD", silver
        assert silver["kind"] == "generated"

    def test_a_smoke_run_reports_its_history_verdict(self, monkeypatch, tmp_path):
        """End to end through `run_backtest`: one modelled symbol, one labelled report.

        Smoke mode keeps it to a few seconds — it trains 20 estimators on a 3-year
        frame — and it is the only test here that exercises the real engine, so the
        report's `history` block is asserted rather than assumed.
        """
        import backtesting.multi_symbol_backtest as msb
        from backtesting import symbol_history

        monkeypatch.setattr(msb, "RESULTS_DIR", tmp_path)
        monkeypatch.setattr(symbol_history, "_fetch_provider", lambda *a, **k: None)

        report = msb.run_backtest(
            years=3,
            oos_frac=0.4,
            target_n=100,
            smoke=True,
            symbols=[("EURUSD=X", "EURUSD", 0.0001)],
        )
        history = report["history"]
        assert history["modelled_symbols"] == ["EURUSD"], history
        assert history["measured_symbols"] == []
        assert history["measured_all"] is False
        assert history["evidence_eligible"] is False
        assert "MODELLED history" in history["caveat"]
        per_symbol = report["symbols"][0]
        assert per_symbol["data_provenance"]["synthetic"] is True

    def test_the_route_serves_the_history_verdict(self, fake_engine, monkeypatch):
        """The flag has to survive the API boundary, or a client cannot tell."""
        import backtesting.multi_symbol_backtest as msb

        # The fixture returns a canned report; this test is about the mapping.
        original = msb.run_backtest

        def with_history(**kwargs):
            report = original(**kwargs)
            report["history"] = {
                "measured_symbols": ["XAUUSD"],
                "modelled_symbols": ["EURUSD"],
                "measured_all": False,
                "evidence_eligible": False,
                "caveat": "1 of 2 symbols ran on MODELLED history (EURUSD): not evidence about those markets",
            }
            return report

        monkeypatch.setattr(msb, "run_backtest", with_history)
        resp = _client().post(URL, json={"symbols": ["XAUUSD", "EURUSD"], "years": 5})
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["history_measured_symbols"] == ["XAUUSD"]
        assert body["history_modelled_symbols"] == ["EURUSD"]
        assert body["history_evidence_eligible"] is False
        assert "MODELLED history" in body["history_caveat"]
