# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.

"""
Behavioural coverage for execution/paper_runner.py: bar aggregation, the
inference signal adapter, fill recording, the EMA crossover engine, the
paper-mode guard and the offline tick source.

Refusal contract (AGENTS.md rule 2): an inference result without a probability
is forwarded as ``probability: None``. It is never filled with 0.5, and a
refused engine produces no order signal.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest import mock

import pytest

pytestmark = pytest.mark.unit


def _mod():
    import execution.paper_runner as pr

    return pr


# ---------------------------------------------------------------------------
# OHLCVBuffer
# ---------------------------------------------------------------------------


class TestOHLCVBuffer:
    def test_first_tick_opens_a_bar_and_completes_none(self):
        buf = _mod().OHLCVBuffer()
        assert buf.on_tick(100.0, ts=0.0) is False
        assert buf.bar_count == 0
        assert buf.tick_count == 1

    def test_bar_completes_after_the_period_and_tracks_high_low(self):
        pr = _mod()
        buf = pr.OHLCVBuffer()
        t0 = 1_000.0
        buf.on_tick(100.0, ts=t0)
        buf.on_tick(105.0, ts=t0 + 1)
        buf.on_tick(98.0, ts=t0 + 2)
        completed = buf.on_tick(101.0, ts=t0 + pr._BAR_PERIOD_S)
        assert completed is True
        assert buf.bar_count == 1
        df = buf.dataframe()
        row = df.iloc[0]
        assert row["open"] == pytest.approx(100.0)
        assert row["high"] == pytest.approx(105.0)
        assert row["low"] == pytest.approx(98.0)
        # The tick that closes the bar is folded into it before the bar is sealed.
        assert row["close"] == pytest.approx(101.0)
        assert row["volume"] == 4  # every tick in the bar, including the first

    def test_empty_dataframe_has_the_documented_columns(self):
        df = _mod().OHLCVBuffer().dataframe()
        assert list(df.columns) == ["open", "high", "low", "close", "volume", "timestamp"]
        assert df.empty

    def test_dataframe_index_is_utc_datetime(self):
        pr = _mod()
        buf = pr.OHLCVBuffer()
        buf.on_tick(1.0, ts=0.0)
        buf.on_tick(1.0, ts=pr._BAR_PERIOD_S)
        df = buf.dataframe()
        assert str(df.index.tz) == "UTC"

    def test_buffer_is_capped(self):
        pr = _mod()
        buf = pr.OHLCVBuffer()
        t = 0.0
        for _ in range(pr._OHLCV_MAX_BARS + 5):
            buf.on_tick(1.0, ts=t)
            t += pr._BAR_PERIOD_S
            buf.on_tick(1.0, ts=t)
        assert buf.bar_count == pr._OHLCV_MAX_BARS

    def test_default_timestamp_uses_wall_clock(self):
        buf = _mod().OHLCVBuffer()
        assert buf.on_tick(1.0) is False


# ---------------------------------------------------------------------------
# InferenceSignalAdapter
# ---------------------------------------------------------------------------


class _Engine:
    def __init__(self, result=None, raise_exc: Exception | None = None):
        self.result = result or {}
        self.raise_exc = raise_exc
        self.calls = 0

    def predict(self, df, symbol=None):
        self.calls += 1
        if self.raise_exc is not None:
            raise self.raise_exc
        return self.result


def _warm(adapter, pr):
    """Push enough completed bars to clear the warm-up gate."""
    t = 0.0
    for _ in range(pr._OHLCV_MIN_BARS + 1):
        adapter.on_tick(100.0, ts=t)
        t += pr._BAR_PERIOD_S
        adapter.on_tick(100.0, ts=t)
        t += 0.0
    return t


class TestInferenceSignalAdapter:
    def test_no_signal_during_warm_up(self):
        pr = _mod()
        a = pr.InferenceSignalAdapter("XAU/USD")
        a._engine = _Engine({"direction": "long", "confidence": 0.99})
        assert a.on_tick(100.0, ts=0.0) is None
        assert a._engine.calls == 0

    def test_long_signal_forwards_probability_none(self):
        """A refused probability is forwarded as None, not coerced to 0.5."""
        pr = _mod()
        a = pr.InferenceSignalAdapter("XAU/USD", threshold=0.5)
        eng = _Engine({"direction": "long", "confidence": 0.9, "probability": None})
        a._engine = eng
        t = _warm(a, pr)
        sig = None
        for _ in range(3):
            t += pr._BAR_PERIOD_S
            sig = a.on_tick(100.0, ts=t) or sig
        assert sig is not None
        assert sig["direction"] == "BUY"
        assert sig["probability"] is None
        assert sig["confidence"] == pytest.approx(0.9)

    def test_scored_probability_is_rounded_and_short_is_sell(self):
        pr = _mod()
        a = pr.InferenceSignalAdapter("XAU/USD", threshold=0.1)
        a._engine = _Engine({"direction": "short", "confidence": 0.8, "probability": 0.123456})
        t = _warm(a, pr)
        sig = None
        for _ in range(3):
            t += pr._BAR_PERIOD_S
            sig = a.on_tick(100.0, ts=t) or sig
        assert sig["direction"] == "SELL"
        assert sig["probability"] == pytest.approx(0.1235)

    def test_neutral_or_below_threshold_yields_no_signal(self):
        pr = _mod()
        a = pr.InferenceSignalAdapter("XAU/USD", threshold=0.7)
        a._engine = _Engine({"direction": "neutral", "confidence": 0.99})
        t = _warm(a, pr)
        t += pr._BAR_PERIOD_S
        assert a.on_tick(100.0, ts=t) is None
        a._engine = _Engine({"direction": "long", "confidence": 0.2})
        t += pr._BAR_PERIOD_S
        assert a.on_tick(100.0, ts=t) is None

    def test_engine_exception_yields_no_signal(self):
        pr = _mod()
        a = pr.InferenceSignalAdapter("XAU/USD")
        a._engine = _Engine(raise_exc=RuntimeError("model down"))
        t = _warm(a, pr)
        t += pr._BAR_PERIOD_S
        assert a.on_tick(100.0, ts=t) is None

    def test_unavailable_engine_yields_no_signal(self):
        pr = _mod()
        a = pr.InferenceSignalAdapter("XAU/USD")
        with mock.patch("ml.inference_engine.get_inference_engine", side_effect=RuntimeError("no model")):
            t = _warm(a, pr)
            t += pr._BAR_PERIOD_S
            assert a.on_tick(100.0, ts=t) is None
        assert a.status()["engine_loaded"] is False

    def test_status_reports_warm_up_state(self):
        pr = _mod()
        a = pr.InferenceSignalAdapter("XAU/USD", threshold=0.6)
        st = a.status()
        assert st["symbol"] == "XAU/USD"
        assert st["warmed_up"] is False
        assert st["threshold"] == pytest.approx(0.6)
        assert st["min_bars"] == pr._OHLCV_MIN_BARS


# ---------------------------------------------------------------------------
# FillRecorder
# ---------------------------------------------------------------------------


class TestFillRecorder:
    def test_record_counts_and_summary_keeps_last_twenty(self):
        rec = _mod().FillRecorder()
        for i in range(25):
            rec._record({"type": "fill_confirmation", "price": 2000.0 + i, "direction": "BUY", "units": 1})
        assert rec.fill_count == 25
        summary = rec.summary()
        assert summary["fill_count"] == 25
        assert len(summary["fills"]) == 20
        assert summary["fills"][-1]["price"] == pytest.approx(2024.0)

    def test_gate_is_told_about_each_fill_without_pnl(self):
        rec = _mod().FillRecorder()
        gate = mock.Mock()
        rec._gate = gate
        rec._record({"type": "fill_confirmation", "price": 1.0})
        gate.record_fill.assert_called_once_with(pnl=None)

    def test_gate_error_does_not_drop_the_fill(self):
        rec = _mod().FillRecorder()
        gate = mock.Mock()
        gate.record_fill.side_effect = RuntimeError("gate offline")
        rec._gate = gate
        rec._record({"type": "fill_confirmation", "price": 1.0})
        assert rec.fill_count == 1

    def test_run_records_only_fill_confirmations(self):
        pr = _mod()
        rec = pr.FillRecorder()
        messages = [
            {"type": "ack"},
            {"type": "fill_confirmation", "price": 1.0, "direction": "SELL"},
        ]

        async def _subscribe(_channel):
            for m in messages:
                yield m

        stop = asyncio.Event()
        with (
            mock.patch.object(rec, "_init_clock"),
            mock.patch.object(rec, "_init_gate"),
            mock.patch("core.event_bus.bus.subscribe", side_effect=_subscribe),
        ):
            asyncio.run(rec.run(stop))
        assert rec.fill_count == 1
        assert rec._running is True


# ---------------------------------------------------------------------------
# TickSignalEngine
# ---------------------------------------------------------------------------


class TestTickSignalEngine:
    def test_fast_must_be_shorter_than_slow(self):
        pr = _mod()
        with pytest.raises(ValueError, match="fast_period"):
            pr.TickSignalEngine("XAU/USD", fast_period=21, slow_period=9)

    def test_first_tick_seeds_and_emits_nothing(self):
        pr = _mod()
        eng = pr.TickSignalEngine("XAU/USD")
        assert eng.on_tick(100.0, ts=0.0) is None
        assert eng.status()["tick_count"] == 1

    def test_upward_crossover_emits_buy(self):
        pr = _mod()
        eng = pr.TickSignalEngine("XAU/USD", fast_period=2, slow_period=5)
        prices = [100.0] * 10 + [90.0] * 6 + [120.0] * 6
        signals = [s for p in prices if (s := eng.on_tick(p)) is not None]
        assert any(s["direction"] == "BUY" for s in signals)
        buy = next(s for s in signals if s["direction"] == "BUY")
        assert 0.0 <= buy["confidence"] <= 1.0
        assert buy["symbol"] == "XAU/USD"

    def test_downward_crossover_emits_sell(self):
        pr = _mod()
        eng = pr.TickSignalEngine("XAU/USD", fast_period=2, slow_period=5)
        prices = [100.0] * 10 + [120.0] * 6 + [80.0] * 6
        signals = [s for p in prices if (s := eng.on_tick(p)) is not None]
        assert any(s["direction"] == "SELL" for s in signals)

    def test_threshold_suppresses_weak_crossovers(self):
        pr = _mod()
        eng = pr.TickSignalEngine("XAU/USD", fast_period=2, slow_period=5, threshold=1.1)
        prices = [100.0] * 10 + [90.0] * 6 + [120.0] * 6
        assert all(eng.on_tick(p) is None for p in prices)

    def test_status_reports_periods(self):
        eng = _mod().TickSignalEngine("XAU/USD", fast_period=3, slow_period=8)
        st = eng.status()
        assert st["fast_period"] == 3
        assert st["slow_period"] == 8


# ---------------------------------------------------------------------------
# PaperRunner guards and offline ticks
# ---------------------------------------------------------------------------


class TestPaperRunnerGuards:
    def test_paper_mode_guard_exits_without_env(self, monkeypatch):
        monkeypatch.delenv("PAPER_TRADING", raising=False)
        with pytest.raises(SystemExit):
            _mod().PaperRunner._enforce_paper_mode()

    def test_paper_mode_guard_passes_with_env(self, monkeypatch):
        monkeypatch.setenv("PAPER_TRADING", "true")
        _mod().PaperRunner._enforce_paper_mode()

    def test_offline_tick_without_router_is_none(self):
        runner = _mod().PaperRunner()
        assert runner._offline_tick() is None

    def test_offline_tick_reads_paper_broker_price(self):
        pr = _mod()
        runner = pr.PaperRunner()
        broker = SimpleNamespace(market_prices={"XAUUSD": 2050.5})
        runner._router = SimpleNamespace(_paper_broker=broker)
        tick = runner._offline_tick()
        assert tick == {"bid": 2050.5, "ask": 2050.5, "mid": 2050.5}

    def test_offline_tick_with_no_price_is_none(self):
        runner = _mod().PaperRunner()
        runner._router = SimpleNamespace(_paper_broker=SimpleNamespace(market_prices={}))
        assert runner._offline_tick() is None

    def test_shutdown_survives_router_error_and_cancels_tasks(self):
        pr = _mod()
        runner = pr.PaperRunner()
        router = mock.Mock()

        async def _boom():
            raise RuntimeError("router stop failed")

        router.stop = _boom
        router.metrics = lambda: {"order_count": 0, "reject_count": 0, "paper_mode": True}
        runner._router = router

        async def _forever():
            await asyncio.sleep(3600)

        async def _go():
            task = asyncio.create_task(_forever())
            runner._tasks = [task]
            await runner._shutdown()
            return task.cancelled() or task.done()

        with mock.patch("core.event_bus.bus.close", new=mock.AsyncMock()):
            assert asyncio.run(_go()) is True
