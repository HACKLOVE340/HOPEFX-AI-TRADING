from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

pytestmark = pytest.mark.unit


def _bars():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return [
        {
            "timestamp": start + timedelta(hours=i),
            "open": 2000.0 + i,
            "high": 2002.0 + i,
            "low": 1998.0 + i,
            "close": 2001.0 + i,
            "volume": 100.0 + i,
        }
        for i in range(3)
    ]


def test_model_frame_preserves_real_open_and_timestamp():
    from core.signal_engine import _build_ohlcv_df

    rows = _bars()
    frame = _build_ohlcv_df({"bars": rows})

    assert list(frame["open"]) == [2000.0, 2001.0, 2002.0]
    assert list(frame["close"]) == [2001.0, 2002.0, 2003.0]
    assert isinstance(frame.index, pd.DatetimeIndex)
    assert frame.index[0] == pd.Timestamp(rows[0]["timestamp"])


def test_model_frame_refuses_to_substitute_close_for_missing_open_history():
    from core.signal_engine import _build_ohlcv_df

    with pytest.raises(ValueError, match="full historical OHLCV"):
        _build_ohlcv_df(
            {
                "prices": [2000.0, 2001.0],
                "highs": [2001.0, 2002.0],
                "lows": [1999.0, 2000.0],
                "volumes": [10.0, 11.0],
            }
        )
