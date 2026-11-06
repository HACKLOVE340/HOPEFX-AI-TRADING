from __future__ import annotations

from datetime import datetime

from typing import Any, cast

import pandas as pd
import pytest

from data_layer.replay.engine import MarketReplayEngine


def _ohlcv_frame() -> pd.DataFrame:
    index = pd.date_range("2026-10-30 12:00", periods=3, freq="h", tz="UTC")
    return pd.DataFrame(
        {
            "open": [1900.0, 1901.0, 1902.0],
            "high": [1901.0, 1902.0, 1903.0],
            "low": [1899.0, 1900.0, 1901.0],
            "close": [1900.5, 1901.5, 1902.5],
            "volume": [1.0, 2.0, 3.0],
        },
        index=index,
    )


class _FrameFetcher:
    def __init__(self, frame: pd.DataFrame) -> None:
        self.frame = frame
        self.requested_timeframe = None

    async def fetch_ohlcv(self, *, symbol, start, end, timeframe_minutes):
        self.requested_timeframe = timeframe_minutes
        return self.frame.copy()


@pytest.mark.asyncio
async def test_replay_ohlcv_with_features_returns_feature_frame(monkeypatch) -> None:
    import ml.features_extended as features_module

    frame = _ohlcv_frame()
    fetcher = _FrameFetcher(frame)
    engine = MarketReplayEngine(fetcher=cast(Any, fetcher))
    feature_frame = frame.assign(feature=[0.1, 0.2, 0.3])
    target = pd.Series([0, 1, 0], index=frame.index)
    monkeypatch.setattr(
        features_module,
        "build_extended_features_with_data_layer",
        lambda **kwargs: (feature_frame, target),
    )

    result = await engine.replay_ohlcv_with_features(
        symbol="XAUUSD",
        start=frame.index[0].to_pydatetime(),
        end=(frame.index[-1] + pd.Timedelta(hours=1)).to_pydatetime(),
        timeframe="H1",
    )

    assert isinstance(result, pd.DataFrame)
    assert "feature" in result.columns
    assert fetcher.requested_timeframe == 60


@pytest.mark.asyncio
async def test_replay_bar_callbacks_receive_concrete_chronological_times(monkeypatch) -> None:
    frame = _ohlcv_frame()
    engine = MarketReplayEngine()
    feature_times: list[datetime] = []
    callback_times: list[datetime] = []

    async def build_frame(**kwargs) -> pd.DataFrame:
        return frame.copy()

    def features(as_of: datetime) -> dict[str, float]:
        feature_times.append(as_of)
        return {"as_of": as_of.timestamp()}

    def callback(bar: pd.Series, values: dict[str, float]) -> None:
        timestamp = bar.name
        assert isinstance(timestamp, pd.Timestamp)
        callback_times.append(timestamp.to_pydatetime())
        assert values["as_of"] == pytest.approx(callback_times[-1].timestamp())

    monkeypatch.setattr(engine, "build_ohlcv_dataframe", build_frame)
    monkeypatch.setattr(engine, "get_replay_features", features)
    start = frame.index[0].to_pydatetime()
    end = (frame.index[-1] + pd.Timedelta(hours=1)).to_pydatetime()

    assert await engine.replay_bar_by_bar("XAUUSD", start, end, callback=callback) == 3
    assert feature_times == sorted(feature_times)
    assert callback_times == feature_times
