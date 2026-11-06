"""The anomaly API reads observed bars through the repository OHLCV store."""

from __future__ import annotations

import pandas as pd


def test_anomaly_loader_uses_the_shared_ohlcv_store(monkeypatch):
    from brokers import ohlcv_store
    from api.ml_anomaly import _load_ohlcv

    frame = pd.DataFrame(
        {
            "open": range(100),
            "high": range(100),
            "low": range(100),
            "close": range(100),
            "volume": range(100),
        }
    )

    class Store:
        def get(self, symbol: str, *, bars: int):
            assert symbol == "XAUUSD"
            assert bars == 80
            return frame

    monkeypatch.setattr(ohlcv_store, "get_ohlcv_store", lambda: Store())

    assert _load_ohlcv("XAUUSD", lookback=80) is frame
