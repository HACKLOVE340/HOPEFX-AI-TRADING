# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Continuous-learning training data: normalisation and the store adapters.

Retraining must train only on real OHLCV columns. An unnamed array, a response
missing OHLC, or an unsupported store must yield no data (None), never a guess.
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import numpy as np
import pandas as pd
import pytest

import ml.continuous_learning as cl


def _ohlcv_frame(n: int = 5) -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")
    c = np.linspace(2000.0, 2010.0, n)
    return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": np.ones(n)}, index=idx)


def _orchestrator(store=None) -> cl.RetrainingOrchestrator:
    orch = cl.RetrainingOrchestrator()
    orch._data_store = store
    return orch


# ── normalisation ───────────────────────────────────────────────────────────


def test_none_and_unnamed_arrays_are_refused():
    assert cl.RetrainingOrchestrator._as_ohlcv_frame(None) is None
    assert cl.RetrainingOrchestrator._as_ohlcv_frame(np.zeros((3, 5))) is None
    assert cl.RetrainingOrchestrator._as_ohlcv_frame([1.0, 2.0]) is None


def test_a_frame_missing_ohlc_columns_is_refused():
    frame = _ohlcv_frame().drop(columns=["low"])
    assert cl.RetrainingOrchestrator._as_ohlcv_frame(frame) is None


def test_a_frame_is_normalised_lowercased_indexed_and_sorted():
    raw = _ohlcv_frame(4).iloc[::-1].copy()  # newest first
    raw.columns = [c.upper() for c in raw.columns]
    out = cl.RetrainingOrchestrator._as_ohlcv_frame(raw)
    assert list(out.columns) == ["open", "high", "low", "close", "volume"]
    assert out.index.is_monotonic_increasing
    assert isinstance(out.index, pd.DatetimeIndex)


def test_volume_is_zero_filled_when_the_store_omits_it():
    frame = _ohlcv_frame().drop(columns=["volume"])
    out = cl.RetrainingOrchestrator._as_ohlcv_frame(frame)
    assert (out["volume"] == 0.0).all()


def test_records_are_accepted_and_nanosecond_timestamps_are_converted():
    base_ns = int(pd.Timestamp("2024-01-01", tz="UTC").value)
    records = [
        {"bar_ts_ns": base_ns + i * 3600 * 10**9, "open": 1.0 + i, "high": 2.0 + i, "low": 0.5, "close": 1.5 + i}
        for i in range(3)
    ]
    out = cl.RetrainingOrchestrator._as_ohlcv_frame(records)
    assert len(out) == 3
    assert out.index[0] == pd.Timestamp("2024-01-01", tz="UTC")


def test_unparseable_timestamps_and_non_numeric_values_are_dropped_not_guessed():
    frame = _ohlcv_frame(4).astype(object)
    frame.iloc[1, frame.columns.get_loc("close")] = "not-a-number"
    frame.index.name = "timestamp"
    frame = frame.reset_index()
    frame["timestamp"] = frame["timestamp"].astype(object)
    frame.loc[2, "timestamp"] = "garbage"
    out = cl.RetrainingOrchestrator._as_ohlcv_frame(frame)
    assert len(out) == 2  # one bad timestamp row, one bad numeric row


# ── store adapters ──────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_no_configured_store_means_no_training_data():
    assert await _orchestrator(None)._collect_training_data() is None


@pytest.mark.asyncio
async def test_get_historical_data_is_preferred_when_present():
    store = MagicMock(spec=["get_historical_data"])
    store.get_historical_data = AsyncMock(return_value=_ohlcv_frame())
    out = await _orchestrator(store)._collect_training_data()
    assert out is not None and len(out) == 5
    kwargs = store.get_historical_data.call_args.kwargs
    assert kwargs["symbol"] == "XAU_USD"
    assert kwargs["timeframe"] == cl._CONTINUOUS_TIMEFRAME_LABEL
    assert isinstance(kwargs["start"], datetime)


@pytest.mark.asyncio
async def test_to_ohlcv_df_adapter_is_called_with_the_serving_timeframe():
    store = MagicMock(spec=["to_ohlcv_df"])
    store.to_ohlcv_df = AsyncMock(return_value=_ohlcv_frame())
    out = await _orchestrator(store)._collect_training_data()
    assert out is not None
    kwargs = store.to_ohlcv_df.call_args.kwargs
    assert kwargs["timeframe_s"] == cl._CONTINUOUS_TIMEFRAME_S
    assert kwargs["limit"] >= 1000


@pytest.mark.asyncio
async def test_a_synchronous_ohlcv_method_is_supported():
    store = MagicMock(spec=["ohlcv"])
    store.ohlcv.return_value = _ohlcv_frame()  # not a coroutine
    out = await _orchestrator(store)._collect_training_data()
    assert out is not None and len(out) == 5


@pytest.mark.asyncio
async def test_read_range_is_the_last_adapter_and_uses_epoch_bounds():
    store = MagicMock(spec=["read_range"])
    store.read_range = AsyncMock(return_value=_ohlcv_frame())
    out = await _orchestrator(store)._collect_training_data()
    assert out is not None
    kwargs = store.read_range.call_args.kwargs
    assert kwargs["end_ts"] > kwargs["start_ts"]


@pytest.mark.asyncio
async def test_a_store_with_no_supported_method_yields_none():
    store = MagicMock(spec=["unrelated"])
    assert await _orchestrator(store)._collect_training_data() is None


@pytest.mark.asyncio
async def test_a_store_error_is_contained_and_yields_none():
    store = MagicMock(spec=["get_historical_data"])
    store.get_historical_data = AsyncMock(side_effect=OSError("db down"))
    assert await _orchestrator(store)._collect_training_data() is None
