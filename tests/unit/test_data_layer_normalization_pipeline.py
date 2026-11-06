from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd

from data_layer.normalization.pipeline import NormalizationPipeline
from data_layer.types import FeedSource, GoldTick


def test_normalize_ohlcv_localizes_index_and_enforces_price_bounds() -> None:
    frame = pd.DataFrame(
        {
            "Open": [1900.0, 1902.0],
            "High": [1899.0, 1901.0],
            "Low": [1901.0, 1903.0],
            "Close": [1900.5, 1902.5],
        },
        index=pd.date_range("2026-10-30 12:00", periods=2, freq="min"),
    )

    result = NormalizationPipeline().normalize_ohlcv(frame)

    assert isinstance(result.index, pd.DatetimeIndex)
    assert str(result.index.tz) == "UTC"
    assert result.iloc[0]["high"] >= max(result.iloc[0]["open"], result.iloc[0]["close"])
    assert result.iloc[0]["low"] <= min(result.iloc[0]["open"], result.iloc[0]["close"])
    assert result["ohlcv_valid"].tolist() == [1, 1]


def test_tick_and_frame_resampling_preserve_ohlcv_values(monkeypatch) -> None:
    monkeypatch.setenv("DQE_STALE_THRESHOLD_S", "600")
    now = datetime.now(timezone.utc)
    first_time = now.replace(second=0, microsecond=0) - timedelta(minutes=1)
    second_time = first_time + timedelta(seconds=30)
    ticks = [
        GoldTick(
            symbol="XAU_USD",
            timestamp=first_time,
            bid=1900.0,
            ask=1900.2,
            mid=1900.1,
            source=FeedSource.METALS_DEV,
        ),
        GoldTick(
            symbol="XAU_USD",
            timestamp=second_time,
            bid=1902.0,
            ask=1902.2,
            mid=1902.1,
            source=FeedSource.METALS_DEV,
        ),
    ]
    pipeline = NormalizationPipeline()

    tick_bars = pipeline.tick_to_ohlcv(ticks, timeframe_minutes=5)
    assert len(tick_bars) == 1
    assert tick_bars.iloc[0]["open"] == 1900.1
    assert tick_bars.iloc[0]["close"] == 1902.1
    assert tick_bars.iloc[0]["volume"] == 2.0

    tick_frame = pd.DataFrame(
        {"mid": [1900.1, 1902.1], "volume": [1.0, 1.0]},
        index=pd.DatetimeIndex([first_time, second_time + timedelta(seconds=90)]),
    )
    aligned = pipeline.align_ticks_to_bars(tick_frame, timeframe_minutes=1, fill_gaps=True)
    assert len(aligned) >= 2
    assert aligned["open"].notna().all()
    assert aligned["ohlcv_valid"].eq(1).all()
