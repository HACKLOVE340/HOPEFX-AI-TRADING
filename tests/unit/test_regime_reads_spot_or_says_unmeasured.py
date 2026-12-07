"""``GET /trading/regime`` reads the platform's own spot bars, or says it measured nothing.

Before: the endpoint fetched yfinance ``GC=F`` — the COMEX gold *futures*
contract — as XAUUSD, which CLAUDE.md forbids ("Do not put a yfinance ticker
back"; futures are not spot). When that fetch failed, it returned its starting
defaults (``ranging``, confidence 0.5, ``medium``, ``neutral``) with
``data_source: "fallback"``: four figures nobody measured, shaped like a
measurement.

After: bars come from the same chain ``GET /trading/ohlcv`` serves (price
engine, live tick bars, the approved bundled exports; for XAUUSD no yfinance
ticker is configured). If there are no bars, or the newest bar is older than
three days, every figure is ``None``, ``data_source`` is ``"unavailable"`` and
``reason`` says why.
"""

from __future__ import annotations

import sys
import time
from typing import Any

import pytest
from fastapi import HTTPException

from api import trading
from api.auth import TokenPayload
from core.app_state import app_state

USER = TokenPayload(sub="regime-test-user")


class _RecordingYF:
    """Stands in for yfinance and records every ticker asked for."""

    def __init__(self) -> None:
        self.tickers: list[str] = []

    def Ticker(self, sym: str) -> Any:
        self.tickers.append(sym)
        raise RuntimeError("no network in tests")


def _bars(n: int, *, start_price: float, step: float, end_ts: float, source: str) -> list[dict]:
    out = []
    for i in range(n):
        c = start_price + step * i
        out.append(
            {
                "timestamp": end_ts - (n - 1 - i) * 3600,
                "open": c - step / 2,
                "high": c + 1.0,
                "low": c - 1.0,
                "close": c,
                "volume": 0,
                "source": source,
            }
        )
    return out


@pytest.fixture
def recorded_yf(monkeypatch: pytest.MonkeyPatch) -> _RecordingYF:
    yf = _RecordingYF()
    monkeypatch.setitem(sys.modules, "yfinance", yf)
    # Development, so the old code's "skip remote fetch in tests" guard does not hide it.
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.setattr(app_state, "regime_router", None, raising=False)
    return yf


@pytest.mark.asyncio
async def test_no_spot_bars_means_unmeasured_not_defaults(monkeypatch, recorded_yf):
    async def no_bars(*a, **k):
        raise HTTPException(status_code=503, detail={"error": "ohlcv_unavailable", "message": "no feed"})

    monkeypatch.setattr(trading, "get_ohlcv", no_bars)
    r = await trading.get_regime_status(symbol="XAUUSD", user=USER)

    assert "GC=F" not in recorded_yf.tickers
    assert r["data_source"] == "unavailable"
    for k in ("regime", "confidence", "volatility", "trend"):
        assert r[k] is None, k
    assert r["bars_analyzed"] == 0
    assert "no feed" in r["reason"]


@pytest.mark.asyncio
async def test_fresh_spot_bars_are_measured_and_named(monkeypatch, recorded_yf):
    bars = _bars(100, start_price=2000.0, step=2.0, end_ts=time.time(), source="price_engine")

    async def fresh(*a, **k):
        return bars

    monkeypatch.setattr(trading, "get_ohlcv", fresh)
    r = await trading.get_regime_status(symbol="XAU/USD", user=USER)

    assert recorded_yf.tickers == []
    assert r["data_source"] == "price_engine"
    assert r["bars_analyzed"] == 100
    assert r["regime"] == "trending_up"
    assert r["trend"] == "bullish"
    assert isinstance(r["confidence"], float)
    assert r["volatility"] in {"low", "medium", "high"}


@pytest.mark.asyncio
async def test_stale_history_is_not_the_current_regime(monkeypatch, recorded_yf):
    old = time.time() - 200 * 86400
    bars = _bars(100, start_price=2000.0, step=2.0, end_ts=old, source="bundled_history")

    async def stale(*a, **k):
        return bars

    monkeypatch.setattr(trading, "get_ohlcv", stale)
    r = await trading.get_regime_status(symbol="XAUUSD", user=USER)

    assert r["data_source"] == "unavailable"
    assert r["regime"] is None and r["confidence"] is None
    assert "old" in r["reason"]
    assert r["as_of"] is not None


@pytest.mark.asyncio
async def test_router_regime_without_bars_leaves_volatility_and_trend_unmeasured(monkeypatch, recorded_yf):
    class Router:
        def status(self) -> dict:
            return {"current_regime": "trending_down", "confidence": 0.8}

    monkeypatch.setattr(app_state, "regime_router", Router(), raising=False)

    async def no_bars(*a, **k):
        raise HTTPException(status_code=503, detail={"error": "ohlcv_unavailable", "message": "no feed"})

    monkeypatch.setattr(trading, "get_ohlcv", no_bars)
    r = await trading.get_regime_status(symbol="XAUUSD", user=USER)

    assert r["data_source"] == "regime_router"
    assert r["regime"] == "trending_down"
    assert r["confidence"] == 0.8
    assert r["volatility"] is None and r["trend"] is None
    assert "GC=F" not in recorded_yf.tickers


@pytest.mark.asyncio
async def test_daily_spot_bars_are_used_when_hourly_is_unavailable(monkeypatch, recorded_yf):
    """XAUUSD has no intraday source without a live feed; fresh daily spot bars still measure it."""
    asked: list[str] = []
    daily = [
        dict(b, timestamp=b["timestamp"])
        for b in _bars(100, start_price=2000.0, step=-2.0, end_ts=time.time(), source="bundled_history")
    ]

    async def by_timeframe(symbol, timeframe="1h", **k):
        asked.append(timeframe)
        if timeframe == "1h":
            raise HTTPException(status_code=503, detail={"error": "ohlcv_unavailable", "message": "no intraday feed"})
        return daily

    monkeypatch.setattr(trading, "get_ohlcv", by_timeframe)
    r = await trading.get_regime_status(symbol="XAUUSD", user=USER)

    assert asked == ["1h", "1d"]
    assert r["timeframe"] == "1d"
    assert r["data_source"] == "bundled_history"
    assert r["regime"] == "trending_down"
    assert "GC=F" not in recorded_yf.tickers
