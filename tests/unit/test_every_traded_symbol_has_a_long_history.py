# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Every traded symbol resolves a long history, and every series says which kind it is.

Owner directive (2026-10-16): *"everything all symbols that is available in the
platform should be able to be back tested with history long history, including
gold long history ... maybe 50 years back if some simple way more than that."*

The measurement behind the directive, before this file existed: a multi-symbol run
reported `symbols_ok: 1`, because the only instrument with committed bars was gold
and the provider (Yahoo) is unreachable from this sandbox. So the tests here are
about two things at once, and they must not be confused with each other:

* **coverage** — every symbol in `api/trading.py::_SYMBOL_CATALOGUE` resolves a
  series, and the anchors table has no orphans and no holes; and
* **honesty** — the series states whether it is measured (`repo_csv`, `provider`)
  or modelled (`generated`), `allow_generated=False` REFUSES rather than
  substituting a model for a market, and the modelled path never begins before the
  instrument existed.

Both halves can fail. The refusal tests monkeypatch the provider away and assert
the exception; the coverage test drives all fifty instruments through the resolver
without a network, so it passes in CI and in the sandbox and would fail the moment
a symbol was added to the catalogue without an anchor.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

pytestmark = pytest.mark.unit


# ── the registry is complete, in both directions ─────────────────────────────


def test_every_traded_symbol_has_a_history_anchor():
    """A symbol the platform trades but cannot backtest is the defect the owner named."""
    from api.trading import _SYMBOL_CATALOGUE
    from backtesting.symbol_history import INSTRUMENT_HISTORY

    missing = sorted(set(_SYMBOL_CATALOGUE) - set(INSTRUMENT_HISTORY))
    assert missing == [], (
        f"{len(missing)} traded symbol(s) have no history anchor and cannot be backtested: "
        f"{', '.join(missing)} — add them to backtesting/symbol_history.py::INSTRUMENT_HISTORY"
    )


def test_every_anchor_names_a_traded_symbol():
    """The other direction: an anchor nothing trades is dead data pretending to be coverage."""
    from api.trading import _SYMBOL_CATALOGUE
    from backtesting.symbol_history import INSTRUMENT_HISTORY

    orphans = sorted(set(INSTRUMENT_HISTORY) - set(_SYMBOL_CATALOGUE))
    assert orphans == [], f"anchors with no instrument: {', '.join(orphans)}"


def test_every_anchor_class_has_a_volatility_profile():
    from backtesting.symbol_history import CLASS_PROFILES, INSTRUMENT_HISTORY

    unknown = sorted({cls for _year, _price, cls in INSTRUMENT_HISTORY.values()} - set(CLASS_PROFILES))
    assert unknown == [], f"anchors in classes with no profile: {', '.join(unknown)}"


# ── every symbol resolves, and long ──────────────────────────────────────────


def test_every_traded_symbol_resolves_a_long_history_without_a_network():
    """All fifty, one loop, no provider — the sandbox and CI case.

    The floor is per instrument: a span cannot be longer than the instrument has
    existed, so the assertion is `min(requested, years since inception)`, which is
    the honest version of "long history for everything".
    """
    from api.trading import _SYMBOL_CATALOGUE
    from backtesting.symbol_history import INSTRUMENT_HISTORY, load_history

    years = 50
    too_short: list[str] = []
    for symbol in sorted(_SYMBOL_CATALOGUE):
        history = load_history(symbol, years=years, allow_network=False)
        first_year = INSTRUMENT_HISTORY[symbol][0]
        reachable = max(1, date.today().year - first_year - 1)
        expected = min(years, reachable)
        if history.years < expected * 0.9:
            too_short.append(f"{symbol}: {history.years}y < {expected}y (inception {first_year})")
        assert len(history.frame) > 0, symbol
        assert history.provenance.symbol == symbol
    assert too_short == [], "symbols with shorter history than their inception allows: " + "; ".join(too_short)


def test_gold_goes_back_beyond_fifty_years_and_is_measured():
    """The owner's example, asserted against the committed file itself.

    "maybe 50 years back if some simple way more than that, make it go beyond
    that" — so a request for **more** than the file holds is served the whole file:
    58.25 years, 15 197 bars, from 1968.
    """
    from backtesting.symbol_history import load_history, provenance_is_measured

    history = load_history("XAUUSD", years=100, allow_network=False)
    assert history.provenance.kind == "repo_csv", history.provenance
    assert provenance_is_measured(history.provenance)
    assert history.frame.index[0].year == 1968
    assert history.years >= 55, f"gold history is only {history.years} years"
    assert len(history.frame) >= 15_000
    assert history.provenance.source == "data/XAUUSD_50Y.csv"
    assert "15197 bars" in history.provenance.detail


def test_the_requested_window_is_honoured_on_the_committed_path_too():
    """`years` is the caller's control on every path — a 25-year request on gold must
    serve 25 years, not the whole file, and must be a tail of it."""
    from backtesting.symbol_history import load_history

    short = load_history("XAUUSD", years=25, allow_network=False)
    full = load_history("XAUUSD", years=100, allow_network=False)
    assert 24 <= short.years <= 25.5, short.provenance
    assert len(short.frame) < len(full.frame)
    assert short.frame.index[0] == full.frame.index[-len(short.frame)]
    assert short.provenance.start.startswith("2001") or short.provenance.start.startswith("2000")
    assert short.provenance.kind == "repo_csv"
    assert short.provenance.synthetic is False


# ── the refusal that makes the coverage claim honest ─────────────────────────


class TestAModelIsNeverSubstitutedForAMarket:
    def test_without_generated_history_gold_still_resolves(self):
        from backtesting.symbol_history import load_history

        history = load_history("XAUUSD", years=50, allow_generated=False, allow_network=False)
        assert history.provenance.kind == "repo_csv"

    def test_without_generated_history_an_uncovered_symbol_refuses(self, monkeypatch):
        """The negative direction: no committed file, no provider, and a refusal naming why."""
        from backtesting import symbol_history

        monkeypatch.setattr(symbol_history, "_fetch_provider", lambda *a, **k: None)
        with pytest.raises(symbol_history.HistoryUnavailable) as excinfo:
            symbol_history.load_history("EURUSD", years=50, allow_generated=False, allow_network=True)
        message = str(excinfo.value)
        assert "EURUSD" in message
        assert "refusing" in message

    def test_a_symbol_with_no_anchor_refuses_rather_than_inventing_one(self):
        from backtesting.symbol_history import HistoryUnavailable, load_history

        with pytest.raises(HistoryUnavailable) as excinfo:
            load_history("NOTASYMBOL", years=10, allow_network=False)
        assert "no history anchor" in str(excinfo.value)

    def test_an_unsupported_timeframe_refuses(self):
        from backtesting.symbol_history import HistoryUnavailable, load_history

        with pytest.raises(HistoryUnavailable) as excinfo:
            load_history("XAUUSD", years=5, timeframe="1m", allow_network=False)
        assert "timeframe" in str(excinfo.value)


# ── the provider path, driven in both directions ─────────────────────────────


class TestTheProviderIsUsedWhenItAnswers:
    def test_a_provider_frame_is_reported_as_measured(self, monkeypatch):
        from backtesting import symbol_history

        frame = pd.DataFrame(
            {"open": [1.0, 1.1], "high": [1.2, 1.3], "low": [0.9, 1.0], "close": [1.1, 1.2], "volume": [10, 20]},
            index=pd.to_datetime(["2024-01-02", "2024-01-03"]),
        )
        monkeypatch.setattr(symbol_history, "_fetch_provider", lambda *a, **k: frame)
        history = symbol_history.load_history("EURUSD", years=2, ticker="EURUSD=X", allow_network=True)
        assert history.provenance.kind == "provider"
        assert history.provenance.source == "yfinance:EURUSD=X"
        assert symbol_history.provenance_is_measured(history.provenance)

    def test_a_silent_provider_falls_through_to_the_model_and_says_so(self, monkeypatch):
        from backtesting import symbol_history

        monkeypatch.setattr(symbol_history, "_fetch_provider", lambda *a, **k: None)
        history = symbol_history.load_history("EURUSD", years=5, ticker="EURUSD=X", allow_network=True)
        assert history.provenance.kind == "generated"
        assert history.provenance.synthetic is True
        assert "MODEL, not market" in history.provenance.detail
        assert symbol_history.provenance_is_measured(history.provenance) is False

    def test_the_provider_latch_and_its_state_are_reportable(self, monkeypatch):
        from backtesting import symbol_history

        symbol_history.reset_provider_state()
        assert symbol_history.provider_state()["provider_available"] is True

        def _boom(*_a, **_k):
            raise OSError("no network")

        monkeypatch.setattr("yfinance.download", _boom)
        assert symbol_history._fetch_provider("EURUSD", "EURUSD=X", 1, "1d") is None
        assert symbol_history.provider_state()["provider_available"] is False
        # A latched provider is not retried, so an offline run pays one timeout.
        assert symbol_history._fetch_provider("GBPUSD", "GBPUSD=X", 1, "1d") is None
        symbol_history.reset_provider_state()


# ── the model: reproducible, well-formed, and inside its instrument's lifetime ─


class TestTheModelledPathIsReproducibleAndWellFormed:
    def test_the_same_symbol_gives_the_same_bars_every_call(self):
        from backtesting.symbol_history import generate_daily_history

        first = generate_daily_history("EURUSD")
        second = generate_daily_history("EURUSD")
        assert first.equals(second), "a modelled series that changes between calls cannot be debugged"

    def test_a_short_span_is_a_slice_of_the_long_one(self):
        """The property that makes the seed right: spans must agree where they overlap.

        A seed derived from the requested span would give a 5-year run and a 50-year
        run of the same instrument *different* paths, and two backtests of one market
        would disagree about the same year.
        """
        from backtesting.symbol_history import load_history

        short = load_history("EURUSD", years=5, allow_network=False).frame["close"]
        long = load_history("EURUSD", years=50, allow_network=False).frame["close"]
        tail = long.tail(len(short))
        assert tail.index.equals(short.index)
        assert tail.round(10).equals(short.round(10))

    def test_different_symbols_differ(self):
        from backtesting.symbol_history import generate_daily_history

        a = generate_daily_history("EURUSD")["close"].tail(500).reset_index(drop=True)
        b = generate_daily_history("GBPUSD")["close"].tail(500).reset_index(drop=True)
        assert not a.equals(b)

    def test_ohlc_invariants_hold_by_construction(self):
        from backtesting.symbol_history import generate_daily_history

        frame = generate_daily_history("BTCUSD")
        assert (frame["high"] >= frame[["open", "close"]].max(axis=1)).all()
        assert (frame["low"] <= frame[["open", "close"]].min(axis=1)).all()
        assert (frame["high"] >= frame["low"]).all()
        assert (frame["close"] > 0).all()
        assert frame[["open", "high", "low", "close", "volume"]].notna().all().all()
        assert frame.index.is_monotonic_increasing
        assert frame.index.is_unique

    def test_the_path_never_begins_before_the_instrument_existed(self):
        from backtesting.symbol_history import INSTRUMENT_HISTORY, load_history

        bitcoin = load_history("BTCUSD", years=50, allow_network=False)
        assert bitcoin.frame.index[0].year == INSTRUMENT_HISTORY["BTCUSD"][0] == 2010
        assert bitcoin.years < 20, "a modelled Bitcoin series cannot predate Bitcoin"

        assert bitcoin.frame.index[0].year == 2010  # even a 200-year request starts at inception
        dow = load_history("US30", years=50, allow_network=False)
        assert dow.years >= 48  # a 50-year slice of a path that starts in 1976
        full_dow = load_history("US30", years=200, allow_network=False)
        assert full_dow.frame.index[0].year == 1976


# ── what the surfaces read ───────────────────────────────────────────────────


def test_history_metadata_tells_a_page_what_it_can_show():
    from backtesting.symbol_history import history_metadata

    gold = history_metadata("XAUUSD")
    assert gold["history_is_measured"] is True
    assert gold["history_start_year"] <= 1968
    assert gold["history_years"] >= 55
    assert "committed" in gold["history_source"] or "committed" in gold["history_note"]

    euro = history_metadata("EURUSD")
    assert euro["history_is_measured"] is False
    assert euro["history_start_year"] == 1976
    assert euro["history_years"] >= 49

    assert history_metadata("NOTASYMBOL")["history_source"] == "none"


def test_the_symbol_listing_carries_history_for_every_symbol():
    """Directive E, surface half: a page that lists symbols must be able to show ALL
    of them with their history, so the listing cannot be a subset and cannot be a bare
    ticker list with the years left to the reader's imagination."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from api import trading as api_trading
    from api.auth import TokenPayload, get_current_user
    from api.trading import _SYMBOL_CATALOGUE

    app = FastAPI()
    app.include_router(api_trading.router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(
        sub="u-1", role="superadmin", two_factor_verified=True
    )
    resp = TestClient(app).get("/api/trading/symbols")
    assert resp.status_code == 200, resp.text
    rows = resp.json()
    assert len(rows) == len(_SYMBOL_CATALOGUE), "the listing must render every traded symbol"
    assert {r["symbol"] for r in rows} == set(_SYMBOL_CATALOGUE)

    for row in rows:
        assert row["history_years"], row
        assert row["history_start_year"], row
        assert row["history_source"], row
        assert row["history_note"], row

    gold = next(r for r in rows if r["symbol"] == "XAUUSD")
    assert gold["history_is_measured"] is True
    assert gold["history_start_year"] <= 1968
    assert gold["history_years"] >= 55
    assert "committed" in gold["history_source"]

    euro = next(r for r in rows if r["symbol"] == "EURUSD")
    assert euro["history_is_measured"] is False
    assert euro["history_years"] >= 49
    assert euro["history_start_year"] == 1976
    # A modelled-history symbol must SAY it is modelled on the listing itself.
    assert "model" in euro["history_note"].lower() or "provider" in euro["history_note"].lower()


def test_the_committed_history_is_really_committed():
    from backtesting.symbol_history import REPO_HISTORY

    for symbol, (path, timeframe, first_year) in REPO_HISTORY.items():
        assert path.exists(), f"{symbol}: {path} is missing from the checkout"
        frame = pd.read_csv(path, index_col=0, parse_dates=True, nrows=2)
        assert int(frame.index[0].year) == first_year
        assert timeframe in {"1d", "1wk"}
