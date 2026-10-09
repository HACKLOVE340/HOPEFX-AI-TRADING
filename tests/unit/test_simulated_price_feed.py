"""
The simulated price feed: a moving, honestly-labelled market when offline.

Owner's report, 2026-10-08: *"the price is not correct … we need an active
symbol moving … real tick working inside the main app."* In this sandbox no
real market-data host is reachable (yfinance/Coinbase/NuclearStreamer all
fail), so the price engine fell through to the paper broker's STATIC seed
table — XAUUSD frozen at 3300.00 with a far-future timestamp. Charts rendered
a flat line and the paper broker refused to fill.

`SimulatedPriceFeed` fills that gap with a moving GBM market seeded from the
broker's reference prices, with correct wall-clock timestamps, realistic
per-symbol volatility/spreads, and warm-started OHLCV history. Every tick is
labelled ``source="simulated"`` so no surface can present it as live, and the
feed only runs when no real source is delivering (or when forced).
"""

from __future__ import annotations

import asyncio
import time


from data.real_time_price_engine import RealTimePriceEngine, Tick
from tests.support.simulated_feed import TIMEFRAME_SECONDS, SimulatedPriceFeed

SYMS = ["XAUUSD", "EURUSD"]


class TestTickStream:
    def test_ticks_are_moving_and_freshly_timestamped(self):
        async def go():
            feed = SimulatedPriceFeed(SYMS, seed=42)
            await feed.start()
            try:
                await asyncio.sleep(2.2)  # a couple of 1s ticks
                tick = feed.get_last_price("XAUUSD")
                assert tick is not None
                assert tick.source == "simulated"
                assert abs(tick.timestamp - time.time()) < 5
                assert tick.ask > tick.bid > 0
                first = tick.mid
                await asyncio.sleep(1.2)
                second = feed.get_last_price("XAUUSD").mid
                assert second != first, "the simulated price must MOVE"
            finally:
                await feed.stop()

        asyncio.run(go())

    def test_seed_makes_the_stream_reproducible(self):
        async def collect(seed):
            feed = SimulatedPriceFeed(["XAUUSD"], seed=seed)
            await feed.start()
            try:
                await asyncio.sleep(1.2)
                return feed.get_last_price("XAUUSD").mid
            finally:
                await feed.stop()

        assert asyncio.run(collect(7)) == asyncio.run(collect(7))

    def test_ticks_reach_registered_callbacks(self):
        async def go():
            feed = SimulatedPriceFeed(SYMS, seed=42)
            seen = []
            feed.register_callback(seen.append)
            await feed.start()
            try:
                await asyncio.sleep(1.2)
            finally:
                await feed.stop()
            return seen

        seen = asyncio.run(go())
        assert seen and all(t.source == "simulated" for t in seen)

    def test_unknown_symbol_has_no_price(self):
        feed = SimulatedPriceFeed(SYMS, seed=42)
        assert feed.get_last_price("NOPEUSD") is None


class TestCandles:
    def test_ohlcv_returns_warm_started_history(self):
        async def go():
            feed = SimulatedPriceFeed(SYMS, seed=42)
            await feed.start()
            try:
                await asyncio.sleep(1.2)
                bars = feed.get_ohlcv("XAUUSD", "1m", 100)
                assert len(bars) == 100
                # Newest last, timestamps ascending, one bar per minute bucket.
                ts = [b.timestamp for b in bars]
                assert ts == sorted(ts)
                assert all(b.high >= b.low for b in bars)
                assert all(b.high >= max(b.open, b.close) for b in bars)
                # The in-progress bar is the newest and carries a current bucket.
                assert bars[-1].timestamp == int(time.time() // 60) * 60
            finally:
                await feed.stop()

        asyncio.run(go())

    def test_warmup_ends_where_live_continues(self):
        """No seam: the last warm-up close is the price the live ticks start from."""

        async def go():
            feed = SimulatedPriceFeed(SYMS, seed=42)
            await feed.start()
            try:
                await asyncio.sleep(1.2)
                bars = feed.get_ohlcv("XAUUSD", "5m", 50)
                live = feed.get_last_price("XAUUSD").mid
                # The live price is within one bar-to-bar move of the last close.
                assert abs(live - bars[-1].close) / bars[-1].close < 0.01
            finally:
                await feed.stop()

        asyncio.run(go())

    def test_all_timeframes_are_served(self):
        async def go():
            feed = SimulatedPriceFeed(SYMS, seed=42)
            await feed.start()
            try:
                await asyncio.sleep(1.2)
                for tf in TIMEFRAME_SECONDS:
                    bars = feed.get_ohlcv("EURUSD", tf, 10)
                    assert len(bars) == 10, tf
            finally:
                await feed.stop()

        asyncio.run(go())

    def test_unknown_timeframe_is_empty(self):
        feed = SimulatedPriceFeed(SYMS, seed=42)
        assert feed.get_ohlcv("XAUUSD", "7y", 10) == []


class TestEngineIntegration:
    def _engine(self, monkeypatch, mode):
        monkeypatch.setenv("PRICE_FEED_MODE", mode)
        monkeypatch.setenv("SIMULATED_TICK_INTERVAL_S", "0.2")
        monkeypatch.setenv("SIMULATED_SEED", "123")
        return RealTimePriceEngine(
            {"symbols": SYMS, "websocket_url": "", "rest_url": ""},
            simulated_feed=SimulatedPriceFeed(SYMS, seed=123),
        )

    def test_forced_mode_starts_immediately_and_labels_ticks(self, monkeypatch):
        eng = self._engine(monkeypatch, "simulated")

        async def go():
            await eng.start()
            try:
                await asyncio.sleep(0.6)
                tick = eng.get_last_price("XAUUSD")
                assert tick is not None
                assert tick.source == "simulated"
                status = eng.get_status()
                assert status["simulated_active"] is True
                assert status["feed_mode"] == "simulated"
                assert status["last_sim_tick_age_s"] is not None
                # OHLCV serves moving simulated candles before any real source.
                bars = await eng.get_ohlcv("XAUUSD", "1m", 20)
                assert len(bars) == 20
            finally:
                await eng.stop()

        asyncio.run(go())

    def test_auto_mode_waits_for_the_grace_period(self, monkeypatch):
        monkeypatch.setenv("PRICE_FEED_MODE", "auto")
        monkeypatch.setenv("SIMULATED_TICK_INTERVAL_S", "0.2")
        monkeypatch.setenv("SIMULATED_START_AFTER_S", "3600")  # not yet
        eng = RealTimePriceEngine(
            {"symbols": SYMS, "websocket_url": "", "rest_url": ""},
            simulated_feed=SimulatedPriceFeed(SYMS, seed=123),
        )

        async def go():
            await eng.start()
            try:
                await asyncio.sleep(0.5)
                assert eng.get_status()["simulated_active"] is False
                assert eng.get_last_price("XAUUSD") is None
            finally:
                await eng.stop()

        asyncio.run(go())

    def test_auto_mode_starts_when_no_real_feed_arrives(self, monkeypatch):
        monkeypatch.setenv("PRICE_FEED_MODE", "auto")
        monkeypatch.setenv("SIMULATED_TICK_INTERVAL_S", "0.2")
        monkeypatch.setenv("SIMULATED_START_AFTER_S", "0")
        eng = RealTimePriceEngine(
            {"symbols": SYMS, "websocket_url": "", "rest_url": ""},
            simulated_feed=SimulatedPriceFeed(SYMS, seed=123),
        )

        async def go():
            await eng.start()
            try:
                await asyncio.sleep(0.6)
                assert eng.get_status()["simulated_active"] is True
                assert eng.get_last_price("XAUUSD").source == "simulated"
            finally:
                await eng.stop()

        asyncio.run(go())

    def test_off_mode_never_starts(self, monkeypatch):
        eng = self._engine(monkeypatch, "off")

        async def go():
            await eng.start()
            try:
                await asyncio.sleep(0.5)
                assert eng.get_status()["simulated_active"] is False
                assert eng.get_last_price("XAUUSD") is None
            finally:
                await eng.stop()

        asyncio.run(go())

    def test_real_tick_wins_over_simulated(self, monkeypatch):
        """In auto mode a real tick arriving after the simulation started
        stands it down — the live feed wins and simulated ticks stop."""
        monkeypatch.setenv("PRICE_FEED_MODE", "auto")
        monkeypatch.setenv("SIMULATED_TICK_INTERVAL_S", "0.2")
        monkeypatch.setenv("SIMULATED_START_AFTER_S", "0")
        eng = RealTimePriceEngine(
            {"symbols": SYMS, "websocket_url": "", "rest_url": ""},
            simulated_feed=SimulatedPriceFeed(SYMS, seed=123),
        )

        async def go():
            await eng.start()
            try:
                await asyncio.sleep(0.5)
                assert eng.get_status()["simulated_active"] is True
                # A real tick arrives (e.g. the internet came back).
                eng._on_price_update(Tick(symbol="XAUUSD", timestamp=time.time(), bid=3301.0, ask=3301.3, mid=3301.15))
                assert eng.get_status()["last_real_tick_age_s"] is not None
                await asyncio.sleep(5.5)  # one watchdog pass (5s) stands it down
                assert eng.get_status()["simulated_active"] is False
                # No simulated price is served any more.
                tick = eng.get_last_price("XAUUSD")
                assert tick is None or tick.source != "simulated"
            finally:
                await eng.stop()

        asyncio.run(go())

    def test_forced_mode_keeps_running_through_real_ticks(self, monkeypatch):
        """PRICE_FEED_MODE=simulated is an operator override for demos: a real
        tick does NOT stand the forced simulation down."""
        monkeypatch.setenv("PRICE_FEED_MODE", "simulated")
        monkeypatch.setenv("SIMULATED_TICK_INTERVAL_S", "0.2")
        eng = RealTimePriceEngine(
            {"symbols": SYMS, "websocket_url": "", "rest_url": ""},
            simulated_feed=SimulatedPriceFeed(SYMS, seed=123),
        )

        async def go():
            await eng.start()
            try:
                await asyncio.sleep(0.3)
                eng._on_price_update(Tick(symbol="XAUUSD", timestamp=time.time(), bid=3301.0, ask=3301.3, mid=3301.15))
                await asyncio.sleep(5.5)
                assert eng.get_status()["simulated_active"] is True
            finally:
                await eng.stop()

        asyncio.run(go())

    def test_sim_tick_is_fanned_out_to_price_callbacks(self, monkeypatch):
        monkeypatch.setenv("PRICE_FEED_MODE", "simulated")
        monkeypatch.setenv("SIMULATED_TICK_INTERVAL_S", "0.2")
        eng = RealTimePriceEngine(
            {"symbols": SYMS, "websocket_url": "", "rest_url": ""},
            simulated_feed=SimulatedPriceFeed(SYMS, seed=123),
        )
        seen = []
        eng.register_price_callback(seen.append)

        async def go():
            await eng.start()
            try:
                await asyncio.sleep(0.6)
            finally:
                await eng.stop()

        asyncio.run(go())
        assert seen and all(t.source == "simulated" for t in seen)


class TestTickSourceField:
    def test_default_source_is_websocket(self):
        t = Tick(symbol="XAUUSD", timestamp=1.0, bid=1.0, ask=1.1, mid=1.05)
        assert t.source == "websocket"

    def test_source_is_persisted_from_the_tick(self):
        """_persist_tick_batch writes tick.source, not a hardcoded value."""
        captured = {}

        class _FakeSession:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def bulk_save_objects(self, rows):
                captured["rows"] = rows

            def commit(self):
                captured["committed"] = True

        class _Factory:
            def __call__(self):
                return _FakeSession()

        eng = RealTimePriceEngine({"symbols": SYMS}, session_factory=_Factory())
        sim_tick = Tick(symbol="XAUUSD", timestamp=time.time(), bid=1.0, ask=1.1, mid=1.05, source="simulated")
        real_tick = Tick(symbol="EURUSD", timestamp=time.time(), bid=1.0, ask=1.1, mid=1.05)
        eng._persist_tick_batch([sim_tick, real_tick])
        rows = captured["rows"]
        assert rows[0].source == "simulated"
        assert rows[1].source == "websocket"
