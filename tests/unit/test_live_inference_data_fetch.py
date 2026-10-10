# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""LiveInferenceLoop data acquisition: OHLCV source order, macro alignment, eligibility inputs.

The stores and the orchestrator are replaced with fakes. A frame is only
returned to the model when it has enough bars, so a short store never leaks
into scoring.
"""

from __future__ import annotations

import importlib
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from ml.live_inference import LiveInferenceLoop


def _frame(n: int, freq: str = "1h") -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=n, freq=freq, tz="UTC")
    c = 2000.0 + np.arange(n, dtype=float)
    return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": np.ones(n)}, index=idx)


def _loop(min_bars: int = 10) -> LiveInferenceLoop:
    return LiveInferenceLoop(symbol="XAUUSD", interval_seconds=0.01, min_bars=min_bars)


@pytest.mark.asyncio
async def test_the_broker_store_answers_first_when_it_has_enough_bars(monkeypatch):
    import brokers.ohlcv_store as store_mod

    store = MagicMock()
    store.get.return_value = _frame(30)
    monkeypatch.setattr(store_mod, "get_ohlcv_store", lambda: store)
    loop = _loop(min_bars=10)
    out = await loop._fetch_ohlcv()
    assert out is not None and len(out) == 30
    store.get.assert_called_once_with("XAUUSD", bars=30)  # min_bars + 20


@pytest.mark.asyncio
async def test_a_short_store_falls_through_to_the_replay_engine(monkeypatch):
    import brokers.ohlcv_store as store_mod

    orch = importlib.import_module("data_layer.orchestrator")
    store = MagicMock()
    store.get.return_value = _frame(3)  # below min_bars
    monkeypatch.setattr(store_mod, "get_ohlcv_store", lambda: store)
    replay = MagicMock()
    replay.get_ohlcv.return_value = _frame(25)
    monkeypatch.setattr(orch, "orchestrator", SimpleNamespace(_replay=replay), raising=False)

    out = await _loop(min_bars=10)._fetch_ohlcv()
    assert out is not None and len(out) == 25
    replay.get_ohlcv.assert_called_once()


@pytest.mark.asyncio
async def test_no_source_with_enough_bars_returns_none(monkeypatch):
    import brokers.ohlcv_store as store_mod

    orch = importlib.import_module("data_layer.orchestrator")
    store = MagicMock()
    store.get.side_effect = RuntimeError("store offline")
    monkeypatch.setattr(store_mod, "get_ohlcv_store", lambda: store)
    monkeypatch.setattr(orch, "orchestrator", SimpleNamespace(_replay=None), raising=False)
    assert await _loop(min_bars=10)._fetch_ohlcv() is None


@pytest.mark.asyncio
async def test_a_replay_error_is_contained_and_yields_none(monkeypatch):
    import brokers.ohlcv_store as store_mod

    orch = importlib.import_module("data_layer.orchestrator")
    monkeypatch.setattr(store_mod, "get_ohlcv_store", lambda: MagicMock(get=MagicMock(return_value=None)))
    replay = MagicMock()
    replay.get_ohlcv.side_effect = OSError("replay disk gone")
    monkeypatch.setattr(orch, "orchestrator", SimpleNamespace(_replay=replay), raising=False)
    assert await _loop(min_bars=10)._fetch_ohlcv() is None


@pytest.mark.asyncio
async def test_macro_is_none_without_a_populated_store_or_bars():
    import unittest.mock as um

    import ml.macro_store as ms

    loop = _loop()
    empty = MagicMock()
    empty.__len__.return_value = 0  # an unpopulated store
    with um.patch.object(ms, "macro_store", empty):
        assert await loop._fetch_macro(_frame(20)) is None

    populated = MagicMock()
    populated.__len__.return_value = 5
    populated.align_to_hourly.return_value = pd.DataFrame()
    with um.patch.object(ms, "macro_store", populated):
        assert await loop._fetch_macro(None) is None
        assert await loop._fetch_macro(pd.DataFrame()) is None
        # aligned to nothing -> None, not an empty frame that would be scored
        assert await loop._fetch_macro(_frame(20)) is None


@pytest.mark.asyncio
async def test_macro_is_aligned_to_the_bars_it_will_be_scored_with():
    import unittest.mock as um

    import ml.macro_store as ms

    aligned = _frame(20)[["close"]].rename(columns={"close": "dxy"})
    populated = MagicMock()
    populated.__len__.return_value = 5
    populated.align_to_hourly.return_value = aligned
    bars = _frame(20)
    with um.patch.object(ms, "macro_store", populated):
        out = await _loop()._fetch_macro(bars)
    assert out is aligned
    populated.align_to_hourly.assert_called_once()


@pytest.mark.asyncio
async def test_a_macro_failure_degrades_to_none_without_raising():
    import unittest.mock as um

    import ml.macro_store as ms

    broken = MagicMock()
    broken.__len__.return_value = 5
    broken.align_to_hourly.side_effect = ValueError("bad index")
    with um.patch.object(ms, "macro_store", broken):
        assert await _loop()._fetch_macro(_frame(20)) is None


def test_eligibility_is_checked_against_the_exact_frame_and_model_path(monkeypatch):
    import ml.model_eligibility as me

    seen = {}

    def _fake(symbol, *, expected_path=None, expected_timeframe_s=None):
        seen.update(symbol=symbol, path=expected_path, tf=expected_timeframe_s)
        return SimpleNamespace(allowed=True, code="ELIGIBLE", reason="ok", model="m")

    monkeypatch.setattr(me, "active_model_eligibility", _fake)
    loop = _loop()
    loop._predictor = SimpleNamespace(model_path="/models/x.pkl")
    verdict = loop._check_model_eligibility(_frame(30, freq="1h"))
    assert verdict.allowed is True
    assert seen == {"symbol": "XAUUSD", "path": "/models/x.pkl", "tf": 3600}


def test_eligibility_on_an_unmeasurable_timeframe_passes_none_not_a_guess(monkeypatch):
    import ml.model_eligibility as me

    seen = {}

    def _fake(symbol, *, expected_path=None, expected_timeframe_s=None):
        seen["tf"] = expected_timeframe_s
        return SimpleNamespace(allowed=False, code="TIMEFRAME_UNMEASURABLE", reason="no timestamps", model="m")

    monkeypatch.setattr(me, "active_model_eligibility", _fake)
    frame = _frame(30).reset_index(drop=True)  # no timestamps to measure
    verdict = _loop()._check_model_eligibility(frame)
    assert seen["tf"] is None
    assert verdict.allowed is False
