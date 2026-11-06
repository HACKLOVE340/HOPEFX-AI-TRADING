# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""RealTimePriceEngine tick persistence (flush -> tick_data) and OHLCV validation.

Uses a fake session factory; no database is touched.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

from data.real_time_price_engine import OHLCV, RealTimePriceEngine, Tick


def _engine(session_factory=None) -> RealTimePriceEngine:
    return RealTimePriceEngine({}, session_factory=session_factory)


def _tick(i: int = 0) -> Tick:
    return Tick(
        symbol="BTC-USD",
        timestamp=1_700_000_000 + i,
        bid=100.0 + i,
        ask=101.0 + i,
        mid=100.5 + i,
        volume=2.0,
        source="websocket",
    )


def _session_factory(session: MagicMock):
    @contextmanager
    def _cm():
        yield session

    return MagicMock(side_effect=_cm)


@pytest.mark.asyncio
async def test_flush_persists_one_batch_and_drains_the_buffer(monkeypatch):
    session = MagicMock()
    eng = _engine(_session_factory(session))
    eng._tick_batch_size = 2
    for i in range(3):
        eng._tick_buffer.append(_tick(i))

    await eng._flush_ticks()

    assert len(eng._tick_buffer) == 1  # batch size 2 drained, one left for the next flush
    session.bulk_save_objects.assert_called_once()
    rows = session.bulk_save_objects.call_args.args[0]
    assert [r.symbol for r in rows] == ["BTC-USD", "BTC-USD"]
    assert rows[0].last_price == pytest.approx(100.5)
    assert rows[0].source == "websocket"
    assert rows[0].timestamp.tzinfo is not None
    session.commit.assert_called_once()


@pytest.mark.asyncio
async def test_flush_with_an_empty_buffer_writes_nothing():
    session = MagicMock()
    eng = _engine(_session_factory(session))
    await eng._flush_ticks()
    session.bulk_save_objects.assert_not_called()


@pytest.mark.asyncio
async def test_a_failed_write_is_logged_and_does_not_raise():
    session = MagicMock()
    session.commit.side_effect = RuntimeError("disk full")
    eng = _engine(_session_factory(session))
    eng._tick_buffer.append(_tick())
    await eng._flush_ticks()  # the flush loop must keep running
    # It must also keep the tick. This asserted `== 0` until safety finding 6
    # was fixed; a failed write used to lose the batch it had already drained.
    assert len(eng._tick_buffer) == 1, "the batch goes back for a retry, not in the bin"


def test_persist_tick_batch_rolls_back_and_reraises_on_session_error():
    session = MagicMock()
    session.bulk_save_objects.side_effect = RuntimeError("constraint")
    eng = _engine(_session_factory(session))
    with pytest.raises(RuntimeError, match="constraint"):
        eng._persist_tick_batch([_tick()])
    session.commit.assert_not_called()


@pytest.mark.asyncio
async def test_tick_flush_loop_flushes_on_its_interval_and_stops_on_cancel():
    session = MagicMock()
    eng = _engine(_session_factory(session))
    eng._tick_flush_interval = 0.001
    eng._tick_buffer.append(_tick())
    task = asyncio.create_task(eng._tick_flush_loop())
    await asyncio.sleep(0.05)
    task.cancel()
    await task  # the loop breaks on CancelledError and returns
    session.bulk_save_objects.assert_called()


def test_validation_passes_clean_bars_through_as_ohlcv_objects():
    eng = _engine()
    bars = [
        OHLCV(timestamp=1, open=10, high=12, low=9, close=11, volume=5),
        OHLCV(timestamp=2, open=11, high=13, low=10, close=12, volume=6),
    ]
    out = eng._validate_ohlcv_list(bars, "BTC-USD")
    assert len(out) == 2
    assert all(isinstance(b, OHLCV) for b in out)
    assert out[1].close == pytest.approx(12.0)


def test_validation_of_an_empty_list_returns_it_unchanged():
    assert _engine()._validate_ohlcv_list([], "BTC-USD") == []


def test_validation_returns_nothing_when_the_validator_is_unavailable(monkeypatch):
    """Renamed and inverted for safety finding 2.5b.

    This asserted `is bars` — the input handed straight back — on the reasoning
    that a validator that cannot run is "non-fatal for the live feed". It is
    non-fatal; it is not harmless. Returning the input means the caller cannot
    tell checked data from unchecked data, and this is the branch that silently
    disabled all OHLCV validation while a dependency was missing. Bars that
    were never examined are now absent rather than acceptable.
    """
    import importlib

    # The engine resolves validate_ohlcv through the public orchestrator seam.
    seam = importlib.import_module("data_layer.orchestrator")

    def _boom(*a, **k):
        raise RuntimeError("validator down")

    monkeypatch.setattr(seam, "validate_ohlcv", _boom)
    bars = [OHLCV(timestamp=1, open=10, high=12, low=9, close=11, volume=5)]
    eng = _engine()

    assert eng._validate_ohlcv_list(bars, "BTC-USD") == []
    assert eng._ohlcv_validation_failures == 1, "and the omission is counted, not just logged"
