from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import pytest

from data_layer.replay.dukascopy import DukascopyFetcher, _parse_timeframe


def test_parse_timeframe_accepts_broker_and_iso_aliases() -> None:
    assert _parse_timeframe("H1") == 60
    assert _parse_timeframe("5m") == 5
    assert _parse_timeframe(15) == 15


@pytest.mark.asyncio
async def test_fetch_ohlcv_resamples_ticks_into_typed_frame(monkeypatch) -> None:
    fetcher = DukascopyFetcher()
    index = pd.date_range("2026-10-30 12:00:01", periods=3, freq="20s", tz="UTC")
    ticks = pd.DataFrame(
        {
            "bid": [1900.0, 1902.0, 1899.0],
            "ask": [1900.2, 1902.2, 1899.2],
            "mid": [1900.1, 1902.1, 1899.1],
            "bid_vol": [1.0, 2.0, 3.0],
            "ask_vol": [1.0, 2.0, 3.0],
        },
        index=index,
    )

    async def fake_fetch_ticks(symbol: str, start: datetime, end: datetime) -> pd.DataFrame:
        return ticks.copy()

    monkeypatch.setattr(fetcher, "fetch_ticks", fake_fetch_ticks)
    result = await fetcher.fetch_ohlcv(
        "XAUUSD",
        datetime(2026, 10, 30, tzinfo=timezone.utc),
        datetime(2026, 10, 30, 23, tzinfo=timezone.utc),
        timeframe_minutes="M1",
    )

    assert len(result) == 1
    bar = result.iloc[0]
    assert bar["open"] == 1900.1
    assert bar["high"] == 1902.1
    assert bar["low"] == 1899.1
    assert bar["close"] == 1899.1
    assert bar["volume"] == 12.0
