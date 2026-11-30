# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The chart had fourteen years of data in the tree and drew none of it.

``/api/trading/ohlcv`` asked the price engine, then yfinance, then — for XAUUSD
daily only — a bundled gold CSV. On a deployment with no broker feed and no
reachable Yahoo, every symbol answered 503 while ``data/approved_sources/ohlcv``
held 70,000 hourly bars per symbol back to 2015. The operator's report was
"the candles have no history and some symbols have none at all", and the data was
on disk the whole time.

The bundled exports are now a first-class chart source for **every** symbol, ahead
of yfinance, and they are labelled: ``source="bundled_history"`` and
``historical_only=True``. Anything finer than hourly is refused with the list of
timeframes that *would* work, because the exports hold no minutes and resampling
daily bars up into "intraday candles" would be a fabrication rather than a
fallback.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.auth import TokenPayload, get_current_user
from api.trading import router
from tests.unit._local_market_data import requires_local_dukascopy

pytestmark = [pytest.mark.unit, requires_local_dukascopy]


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: TokenPayload(sub="op-super", role="superadmin")
    return TestClient(app)


@pytest.fixture(autouse=True)
def _no_price_engine(monkeypatch):
    """Isolate the bundled-history leg: no engine, no Yahoo, no network."""
    from api import trading

    monkeypatch.setattr(trading, "app_state", None, raising=False)


@pytest.mark.parametrize(
    ("symbol", "timeframe", "minimum_bars"),
    [
        ("EURUSD", "1h", 50),
        ("GBPUSD", "1h", 50),
        ("USDJPY", "1h", 50),
        ("XAUUSD", "1h", 50),
        ("BTCUSD", "1h", 50),
        ("ETHUSD", "1h", 50),
        ("AUDUSD", "1h", 50),
        ("USDCHF", "1h", 50),
        ("EURUSD", "1d", 50),
        ("EURUSD", "1w", 20),
        ("EURUSD", "1M", 6),
    ],
)
def test_every_universe_symbol_has_chart_history_without_a_feed(symbol, timeframe, minimum_bars):
    response = _client().get(f"/api/trading/ohlcv/{symbol}", params={"timeframe": timeframe, "limit": 60})
    assert response.status_code == 200, response.text
    bars = response.json()
    assert len(bars) >= minimum_bars
    assert all(bar["historical_only"] is True for bar in bars)
    assert all(bar["source"] == "bundled_history" for bar in bars)
    assert [bar["timestamp"] for bar in bars] == sorted(bar["timestamp"] for bar in bars)
    assert all(bar["high"] >= max(bar["open"], bar["close"]) for bar in bars)


def test_hourly_history_spans_years_not_days():
    """The complaint was not "no bars", it was "no history". Sixty hourly bars is 60."""
    bars = _client().get("/api/trading/ohlcv/EURUSD", params={"timeframe": "1h", "limit": 5000}).json()
    assert len(bars) == 5000
    span_days = (bars[-1]["timestamp"] - bars[0]["timestamp"]) / 86400
    assert span_days > 200, f"only {span_days:.0f} days of hourly history"


def test_a_timeframe_no_export_covers_says_which_ones_do():
    response = _client().get("/api/trading/ohlcv/EURUSD", params={"timeframe": "5m", "limit": 60})
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["error"] == "ohlcv_unavailable"
    assert "1h" in detail["available_timeframes"]


def test_the_four_hour_bars_come_from_the_export_not_a_resample_of_daily():
    bars = _client().get("/api/trading/ohlcv/XAUUSD", params={"timeframe": "4h", "limit": 40}).json()
    assert len(bars) == 40
    gaps = {bars[i + 1]["timestamp"] - bars[i]["timestamp"] for i in range(len(bars) - 1)}
    # 4h spacing with the weekend closed: Friday 20:00 → Sunday 20:00 is a 48h gap
    # and is a fact about the market, not a defect in the bars.
    assert all(gap % (4 * 3600) == 0 for gap in gaps), f"not 4h spacing: {sorted(gaps)[:5]}"
    assert max(gaps) <= 4 * 86400, f"a gap longer than a long weekend: {max(gaps) / 86400:.1f}d"


def test_bundled_history_is_refused_rather_than_faked_for_minutes():
    from api.trading import _bundled_history_bars

    assert _bundled_history_bars("EURUSD", "5m", 100) == []
    assert _bundled_history_bars("EURUSD", "1h", 10) != []


def test_the_refusal_lists_timeframes_for_symbols_other_than_gold():
    from api.trading import _servable_fallback_timeframes

    assert "1h" in _servable_fallback_timeframes("EURUSD")
    assert "1d" in _servable_fallback_timeframes("USDJPY")
    assert _servable_fallback_timeframes("NOPE") == ("1h",) or _servable_fallback_timeframes("NOPE") == ()


def test_history_meta_names_where_the_bars_came_from():
    from ml.approved_exports import history_bars

    bars, meta = history_bars("EURUSD", timeframe="1h", limit=25)
    assert len(bars) == 25
    assert meta["source"] == "bundled_history"
    assert meta["historical_only"] is True
    assert meta["export_timeframe"] == "H1"
    assert meta["as_of"] == bars[-1]["timestamp"]


def test_monthly_and_minute_are_not_the_same_request():
    """`1M` is a month; lowercasing before parsing turned it into a minute."""
    from ml.approved_exports import history_bars

    monthly, monthly_meta = history_bars("XAUUSD", timeframe="1M", limit=6)
    minute, minute_meta = history_bars("XAUUSD", timeframe="1m", limit=6)
    assert len(monthly) == 6 and monthly_meta["export_timeframe"] == "MN1"
    assert minute == [] and "minute" not in minute_meta.values()
