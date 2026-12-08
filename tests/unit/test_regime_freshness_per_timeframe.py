"""``GET /trading/regime`` judges freshness per candidate, not after choosing one.

Before: ``_regime_bars`` returned the first timeframe with at least 20 usable
bars, and only then did ``get_regime_status`` apply the three-day staleness
check. A stale hourly series therefore ended the search: the route answered
"unavailable" without trying daily bars, and for BTCUSD / ETHUSD — whose
bundled H1 export ends 2026-11-01 and is served by ``get_ohlcv`` *before* the
configured yfinance tickers (BTC-USD, ETH-USD) — without ever reaching a
current source.

After: a stale candidate is skipped with its reason and the next one is tried.
A stale *bundled export* is followed by the symbol's configured yfinance
ticker for the same timeframe. XAUUSD has no yfinance ticker by design and
must never be fetched from Yahoo (CLAUDE.md, "Do not put a yfinance ticker
back").
"""

from __future__ import annotations

import sys
import time
from typing import Any

import pandas as pd
import pytest
import yaml

from api import trading
from api.auth import TokenPayload
from core.app_state import app_state

USER = TokenPayload(sub="regime-freshness-user")
DAY = 86400


def _bars(n: int, *, step: float, end_ts: float, spacing: float, source: str) -> list[dict]:
    out = []
    for i in range(n):
        c = 2000.0 + step * i
        out.append(
            {
                "timestamp": end_ts - (n - 1 - i) * spacing,
                "open": c - step / 2,
                "high": c + 1.0,
                "low": c - 1.0,
                "close": c,
                "volume": 0,
                "source": source,
                "historical_only": source == "bundled_history",
            }
        )
    return out


class _FakeYF:
    """yfinance stand-in: records tickers; serves fresh hourly bars for those in ``serves``."""

    def __init__(self, serves: set[str]) -> None:
        self.tickers: list[str] = []
        self.serves = serves

    def Ticker(self, sym: str) -> Any:
        self.tickers.append(sym)
        serves = sym in self.serves

        class _T:
            def history(self, period: str, interval: str, auto_adjust: bool = True) -> pd.DataFrame:
                if not serves:
                    raise RuntimeError("no network in tests")
                idx = pd.date_range(end=pd.Timestamp.now(tz="UTC").floor("h"), periods=120, freq="1h")
                closes = [60000.0 + 50.0 * i for i in range(120)]
                return pd.DataFrame(
                    {
                        "Open": [c - 10 for c in closes],
                        "High": [c + 30 for c in closes],
                        "Low": [c - 30 for c in closes],
                        "Close": closes,
                        "Volume": [1.0] * 120,
                    },
                    index=idx,
                )

        return _T()


@pytest.fixture
def chain(monkeypatch: pytest.MonkeyPatch):
    """The real ``get_ohlcv`` chain with no price engine and no live ticks."""
    monkeypatch.setattr(app_state, "regime_router", None, raising=False)
    monkeypatch.setattr(app_state, "price_engine", None, raising=False)
    monkeypatch.setattr(trading, "_live_tick_bars", lambda *a, **k: [])
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("ENVIRONMENT", raising=False)

    def install(serves: set[str]) -> _FakeYF:
        yf = _FakeYF(serves)
        monkeypatch.setitem(sys.modules, "yfinance", yf)
        return yf

    return install


@pytest.mark.asyncio
async def test_stale_hourly_falls_through_to_fresh_daily(monkeypatch, chain):
    yf = chain(set())
    now = time.time()
    stale_h1 = _bars(100, step=2.0, end_ts=now - 30 * DAY, spacing=3600, source="bundled_history")
    fresh_d1 = _bars(100, step=-2.0, end_ts=now - 3600, spacing=DAY, source="bundled_history")
    asked: list[str] = []

    def bundled(symbol: str, timeframe: str, limit: int) -> list[dict]:
        asked.append(timeframe)
        return stale_h1 if timeframe == "1h" else fresh_d1

    monkeypatch.setattr(trading, "_bundled_history_bars", bundled)
    r = await trading.get_regime_status(symbol="XAUUSD", user=USER)

    assert asked == ["1h", "1d"]
    assert r["data_source"] == "bundled_history"
    assert r["timeframe"] == "1d"
    assert r["regime"] == "trending_down"
    assert r["bars_analyzed"] == 100
    assert yf.tickers == [], "XAUUSD has no yfinance ticker and must never be fetched from Yahoo"


@pytest.mark.asyncio
async def test_stale_bundled_hourly_gives_way_to_a_fresh_live_source(monkeypatch, chain):
    yf = chain({"BTC-USD"})
    stale = _bars(100, step=2.0, end_ts=time.time() - 36 * DAY, spacing=3600, source="bundled_history")
    monkeypatch.setattr(trading, "_bundled_history_bars", lambda s, tf, limit: stale)

    r = await trading.get_regime_status(symbol="BTCUSD", user=USER)

    assert "BTC-USD" in yf.tickers
    assert r["data_source"] == "yfinance"
    assert r["timeframe"] == "1h"
    assert r["regime"] == "trending_up"
    assert r["bars_analyzed"] >= 20
    assert r["reason"] is None


@pytest.mark.asyncio
async def test_every_candidate_stale_is_unavailable_with_each_reason(monkeypatch, chain):
    yf = chain(set())  # BTC-USD configured but Yahoo answers nothing
    stale = _bars(100, step=2.0, end_ts=time.time() - 36 * DAY, spacing=3600, source="bundled_history")
    monkeypatch.setattr(trading, "_bundled_history_bars", lambda s, tf, limit: stale)

    r = await trading.get_regime_status(symbol="BTCUSD", user=USER)

    assert r["data_source"] == "unavailable"
    assert r["regime"] is None and r["confidence"] is None and r["bars_analyzed"] == 0
    assert "1h" in r["reason"] and "1d" in r["reason"]
    assert "old" in r["reason"]
    assert r["as_of"] is not None, "the age of the newest bar seen is still reported"
    assert "BTC-USD" in yf.tickers


@pytest.mark.asyncio
async def test_xauusd_stale_everywhere_never_asks_yahoo(monkeypatch, chain):
    yf = chain({"GC=F", "XAUUSD", "XAUUSD=X"})
    stale = _bars(100, step=2.0, end_ts=time.time() - 36 * DAY, spacing=3600, source="bundled_history")
    monkeypatch.setattr(trading, "_bundled_history_bars", lambda s, tf, limit: stale)

    r = await trading.get_regime_status(symbol="XAUUSD", user=USER)

    assert r["data_source"] == "unavailable"
    assert yf.tickers == []


def test_xauusd_yfinance_ticker_stays_empty():
    with open("config/multi_source_feed.yaml", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    assert cfg["multi_source_feed"]["symbols"]["XAUUSD"]["yfinance_ticker"] == ""


@pytest.mark.asyncio
async def test_injection_without_the_freshness_guard_the_search_stops_at_stale_bars(monkeypatch, chain):
    """Rule 1 evidence for ``_regime_staleness``.

    Switch the per-candidate guard off: the stale hourly series is accepted as the
    candidate, daily bars are never asked for, and the route falls back to its
    second line (the post-selection staleness check in ``get_regime_status``),
    which still refuses — so stale bars are never reported as current, but a
    current daily series is missed. That is exactly the pre-2026-12-07 defect.
    """
    chain(set())
    now = time.time()
    stale_h1 = _bars(100, step=2.0, end_ts=now - 30 * DAY, spacing=3600, source="bundled_history")
    fresh_d1 = _bars(100, step=-2.0, end_ts=now - 3600, spacing=DAY, source="bundled_history")
    asked: list[str] = []

    def bundled(symbol: str, timeframe: str, limit: int) -> list[dict]:
        asked.append(timeframe)
        return stale_h1 if timeframe == "1h" else fresh_d1

    monkeypatch.setattr(trading, "_bundled_history_bars", bundled)

    guarded = await trading.get_regime_status(symbol="XAUUSD", user=USER)
    assert asked == ["1h", "1d"]
    assert guarded["timeframe"] == "1d" and guarded["regime"] == "trending_down"

    calls: list[str] = []

    def no_guard(usable: list[dict], source: str) -> None:
        calls.append(source)

    monkeypatch.setattr(trading, "_regime_staleness", no_guard)
    asked.clear()
    injected = await trading.get_regime_status(symbol="XAUUSD", user=USER)

    assert calls, "the injection did not apply: _regime_staleness was never consulted"
    assert asked == ["1h"], "with the guard removed the stale hourly series ends the search"
    assert injected["data_source"] == "unavailable" and injected["regime"] is None
    assert "old" in injected["reason"], "the post-selection check is the only thing left refusing"
