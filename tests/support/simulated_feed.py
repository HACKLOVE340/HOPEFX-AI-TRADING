# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
tests/support/simulated_feed.py
===============================
SimulatedPriceFeed — a DEV/TEST-ONLY, clearly-labelled tick generator.

Status (owner decision D1, 2026-10-09): this module is no longer part of the
runtime price path. The price engine does not import it. A dev or test harness
injects an instance through ``RealTimePriceEngine(..., simulated_feed=...)``.
It is never a fallback for production prices.

Why this exists
---------------
The platform's real sources are a broker/NuclearStreamer WebSocket, a Coinbase
REST feed, and yfinance.  On a host with no route to those (an air-gapped dev
sandbox, a demo laptop, a CI runner), every source fails and the price engine
falls through to the paper broker's *static* seed table: XAUUSD frozen at
3300.00 with a far-future timestamp.  A frozen price is worse than no price —
charts render a flat line, the paper broker refuses to fill (stale), and the
operator cannot tell "no data" from "the market is closed".

This feed fills that gap with a *moving* market: a per-symbol geometric
Brownian motion seeded from the broker's reference prices, ticking on a
wall-clock interval with correct current timestamps, realistic per-symbol
volatility and spreads, and full OHLCV candle aggregation with warm-up
history — so every downstream consumer (price header, candlestick chart,
paper broker fills, pattern detection, signal engine) behaves exactly as it
would against a live feed.

Honesty rules (non-negotiable)
------------------------------
1. Every tick carries ``source="simulated"``.  It is persisted with that
   source, exposed in engine status, and broadcast on the WebSocket so the
   UI can badge it.  Nothing downstream may present these prices as live.
2. Only a harness that injects the feed can run it. Inside an injected engine,
   auto mode runs it when no real source is producing ticks, and forced mode
   runs it unconditionally. When a real feed starts delivering, the feed
   stands down.
3. The default ``PRICE_FEED_MODE`` is ``off``. With no injected feed, every
   mode is a logged no-op.

It is a *simulation*, not a data vendor: results produced against it cannot
validate performance (the same rule the paper broker already documents for
its hardcoded seeds).

Environment
-----------
SIMULATED_TICK_INTERVAL_S   seconds between ticks per symbol (default 1.0)
SIMULATED_WARMUP_BARS       closed bars of history synthesised per timeframe
                            on first request (default 300)
SIMULATED_SEED              optional int for a reproducible stream (tests)
SIMULATED_ANNUAL_VOL_<SYM>  per-symbol annualised volatility override, e.g.
                            SIMULATED_ANNUAL_VOL_XAUUSD=0.15
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import random
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable

logger = logging.getLogger(__name__)

# ── Per-symbol market personalities ───────────────────────────────────────────
# (reference price, annualised volatility, spread)
# References are the paper broker's seed table so the simulation starts where
# the deployment's own numbers start; the broker's live table overrides them
# when it is readable.
DEFAULT_PROFILES: dict[str, tuple[float, float, float]] = {
    "XAUUSD": (3300.0, 0.12, 0.30),
    "XAGUSD": (38.0, 0.22, 0.03),
    "EURUSD": (1.0850, 0.06, 0.00010),
    "GBPUSD": (1.2700, 0.07, 0.00020),
    "USDJPY": (149.50, 0.08, 0.02),
    "BTCUSD": (97000.0, 0.45, 10.0),
    "ETHUSD": (3500.0, 0.50, 1.0),
    "AUDUSD": (0.6550, 0.07, 0.00010),
    "USDCHF": (0.8800, 0.06, 0.00010),
    "NZDUSD": (0.6050, 0.08, 0.00010),
    "USDCAD": (1.3600, 0.06, 0.00020),
}

# Timeframe label → seconds per bar (same labels the engine serves).
TIMEFRAME_SECONDS: dict[str, int] = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
    "1w": 604800,
}

SECONDS_PER_YEAR = 365.0 * 24.0 * 3600.0


@dataclass
class _SymbolState:
    mid: float
    vol: float  # annualised
    spread: float


class SimulatedPriceFeed:
    """A moving, honestly-labelled simulated market for offline/demo operation.

    Interface mirrors the parts of ``RealTimePriceEngine`` the engine itself
    consumes: ``start``/``stop``/``register_callback``/``get_last_price``/
    ``get_ohlcv`` plus an ``active`` flag.
    """

    def __init__(
        self,
        symbols: list[str],
        config: dict[str, Any] | None = None,
        seed: int | None = None,
    ) -> None:
        self.symbols = [s.replace("/", "").replace("_", "").upper() for s in symbols]
        self.config = config or {}

        self._interval = float(os.getenv("SIMULATED_TICK_INTERVAL_S", "1.0"))
        if self._interval <= 0:
            self._interval = 1.0
        self._warmup_bars = int(os.getenv("SIMULATED_WARMUP_BARS", "300"))
        if seed is None:
            raw = os.getenv("SIMULATED_SEED", "").strip()
            seed = int(raw) if raw.isdigit() else None
        self._rng = random.Random(seed)

        self._callbacks: list[Callable[[Any], None]] = []
        self._last_tick: dict[str, Any] = {}
        self._states: dict[str, _SymbolState] = {}
        # Closed bars per symbol per timeframe, plus the in-progress bar.
        self._candles: dict[str, dict[str, list]] = {}
        self._current: dict[str, dict[str, Any]] = {}
        # Warm-up history is synthesised once per (symbol, timeframe).
        self._warmed: set[tuple[str, str]] = set()
        # Raw tick ring per symbol for on-demand aggregation (bounded).
        self._tick_ring: dict[str, deque] = {}

        self.active = False
        self._task: asyncio.Task | None = None
        self._started_at: float | None = None
        self._tick_count = 0

    # ── lifecycle ────────────────────────────────────────────────────────────

    async def start(self) -> None:
        """Seed the states and start the tick loop."""
        if self.active:
            return
        self._seed_states()
        self.active = True
        self._started_at = time.time()
        self._task = asyncio.create_task(self._tick_loop(), name="simulated-price-feed")
        logger.warning(
            "SIMULATED price feed active for %s — prices are model-generated "
            "(source='simulated'), not live market data. Set PRICE_FEED_MODE=off "
            "to disable or provide a real feed (WS_PRICE_FEED_URL / REST_PRICE_FEED_URL).",
            ", ".join(self.symbols),
        )

    async def stop(self) -> None:
        self.active = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None

    def register_callback(self, callback: Callable[[Any], None]) -> None:
        self._callbacks.append(callback)

    # ── seeding ──────────────────────────────────────────────────────────────

    def _seed_states(self) -> None:
        """Reference prices: the broker's live table first, defaults second."""
        broker_prices: dict[str, float] = {}
        try:
            from core.app_state import app_state  # type: ignore[import]

            broker = getattr(app_state, "broker", None)
            raw = getattr(broker, "market_prices", {}) if broker else {}
            for sym, price in (raw or {}).items():
                try:
                    key = str(sym).replace("/", "").replace("_", "").upper()
                    val = float(price)
                    if val > 0:
                        broker_prices[key] = val
                except (TypeError, ValueError):
                    continue
        except Exception:  # pragma: no cover — defensive
            broker_prices = {}

        for sym in self.symbols:
            ref, vol, spread = DEFAULT_PROFILES.get(sym, (broker_prices.get(sym, 1.0), 0.10, 0.0002))
            if sym in broker_prices:
                ref = broker_prices[sym]
            env_vol = os.getenv(f"SIMULATED_ANNUAL_VOL_{sym}", "").strip()
            if env_vol:
                try:
                    vol = float(env_vol)
                except ValueError:
                    pass
            self._states[sym] = _SymbolState(
                mid=ref,
                vol=max(vol, 0.0),
                spread=max(spread, ref * 1e-6),
            )
            self._candles[sym] = {}
            self._current[sym] = {}
            self._tick_ring[sym] = deque(maxlen=20000)

    # ── tick generation ──────────────────────────────────────────────────────

    def _advance(self, sym: str, dt_seconds: float) -> float:
        """One GBM step; returns the new mid. dt in seconds."""
        state = self._states[sym]
        dt_years = max(dt_seconds, 0.0) / SECONDS_PER_YEAR
        sigma = state.vol
        drift = -0.5 * sigma * sigma  # risk-neutral drift
        shock = sigma * math.sqrt(dt_years) * self._rng.gauss(0.0, 1.0)
        state.mid = max(state.mid * math.exp(drift * dt_years + shock), state.mid * 0.5)
        return state.mid

    async def _tick_loop(self) -> None:
        while self.active:
            try:
                await asyncio.sleep(self._interval)
                if not self.active:
                    break
                now = time.time()
                for sym in self.symbols:
                    if sym not in self._states:
                        continue
                    self._emit_tick(sym, now)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Simulated feed tick loop error: %s", exc)
                await asyncio.sleep(self._interval)

    def _emit_tick(self, sym: str, ts: float) -> None:
        state = self._states[sym]
        mid = self._advance(sym, self._interval)
        half = state.spread / 2.0
        # Local import to avoid a hard dependency cycle at module import time.
        from data.real_time_price_engine import Tick

        tick = Tick(
            symbol=sym,
            timestamp=ts,
            bid=mid - half,
            ask=mid + half,
            mid=mid,
            volume=round(self._rng.uniform(0.2, 3.0), 4),
            source="simulated",
        )
        self._last_tick[sym] = tick
        self._tick_ring[sym].append(tick)
        self._tick_count += 1
        self._update_candles(sym, tick)
        for cb in list(self._callbacks):
            try:
                cb(tick)
            except Exception as exc:
                logger.error("Simulated feed callback error: %s", exc)

    # ── candle aggregation ───────────────────────────────────────────────────

    def _update_candles(self, sym: str, tick) -> None:
        from data.real_time_price_engine import OHLCV

        for tf, secs in TIMEFRAME_SECONDS.items():
            bucket = math.floor(tick.timestamp / secs) * secs
            cur = self._current[sym].get(tf)
            if cur is None or cur.timestamp != bucket:
                if cur is not None:
                    bars = self._candles[sym].setdefault(tf, [])
                    bars.append(cur)
                    if len(bars) > 5000:
                        del bars[: len(bars) - 5000]
                self._current[sym][tf] = OHLCV(
                    timestamp=bucket,
                    open=tick.mid,
                    high=tick.mid,
                    low=tick.mid,
                    close=tick.mid,
                    volume=tick.volume,
                )
            else:
                cur.high = max(cur.high, tick.mid)
                cur.low = min(cur.low, tick.mid)
                cur.close = tick.mid
                cur.volume += tick.volume

    def _warmup(self, sym: str, timeframe: str, limit: int) -> None:
        """Synthesise closed history so a chart opens with a full series.

        Runs the same GBM backwards from the current mid so the warm-up ends
        exactly where live trading continues — no seam, no jump.
        """
        from data.real_time_price_engine import OHLCV

        secs = TIMEFRAME_SECONDS.get(timeframe)
        if secs is None:
            return
        key = (sym, timeframe)
        if key in self._warmed:
            return
        self._warmed.add(key)
        state = self._states.get(sym)
        if state is None:
            return
        n = max(int(limit), self._warmup_bars)
        end_mid = state.mid
        # Walk the GBM backwards: generate forward from a start price chosen so
        # the final close lands on end_mid is needlessly clever; instead run
        # forward from end_mid * exp(-total_move) using the same step law, then
        # shift the whole series so its last close equals end_mid (a pure
        # translation — GBM increments are multiplicative, so translating the
        # price level preserves the shape of the moves).
        dt_years = secs / SECONDS_PER_YEAR
        sigma = state.vol
        start = end_mid * math.exp(-0.5 * sigma * sigma * dt_years * n)
        prices = [start]
        for _ in range(n):
            drift = -0.5 * sigma * sigma
            shock = sigma * math.sqrt(dt_years) * self._rng.gauss(0.0, 1.0)
            prices.append(prices[-1] * math.exp(drift * dt_years + shock))
        # Shift so the final price is the live mid.
        shift = end_mid / prices[-1]
        bars: list[OHLCV] = []
        now_bucket = math.floor(time.time() / secs) * secs
        for i in range(n):
            ts = now_bucket - (n - i) * secs
            op = prices[i] * shift
            cl = prices[i + 1] * shift
            hi = max(op, cl) * (1 + abs(self._rng.gauss(0, sigma * math.sqrt(dt_years) * 0.3)))
            lo = min(op, cl) * (1 - abs(self._rng.gauss(0, sigma * math.sqrt(dt_years) * 0.3)))
            bars.append(
                OHLCV(
                    timestamp=ts,
                    open=op,
                    high=hi,
                    low=lo,
                    close=cl,
                    volume=round(self._rng.uniform(50, 500), 2),
                )
            )
        self._candles[sym][timeframe] = bars
        # Seed the in-progress bar from the last warm-up close.
        self._current[sym][timeframe] = OHLCV(
            timestamp=now_bucket,
            open=bars[-1].close,
            high=bars[-1].close,
            low=bars[-1].close,
            close=bars[-1].close,
            volume=0.0,
        )
        # Backfill the tick ring so on-demand aggregation agrees with the bars.
        ring = self._tick_ring[sym]
        for b in bars[-500:]:
            ring.append(type("T", (), {"timestamp": float(b.timestamp), "mid": b.close, "volume": b.volume})())

    # ── reads ────────────────────────────────────────────────────────────────

    def get_last_price(self, symbol: str) -> Any | None:
        """The most recent simulated tick, or None before the first tick."""
        return self._last_tick.get(symbol.replace("/", "").replace("_", "").upper())

    def get_ohlcv(self, symbol: str, timeframe: str, limit: int = 100) -> list:
        """Closed bars plus the in-progress bar, newest last — chart-ready."""
        sym = symbol.replace("/", "").replace("_", "").upper()
        if sym not in self._states:
            return []
        if timeframe not in TIMEFRAME_SECONDS:
            return []
        self._warmup(sym, timeframe, limit)
        bars = list(self._candles[sym].get(timeframe, []))
        cur = self._current[sym].get(timeframe)
        if cur is not None:
            bars = bars + [cur]
        if limit and len(bars) > limit:
            bars = bars[-limit:]
        return bars

    # ── status ───────────────────────────────────────────────────────────────

    def get_status(self) -> dict[str, Any]:
        return {
            "active": self.active,
            "source": "simulated",
            "symbols": list(self.symbols),
            "tick_interval_s": self._interval,
            "ticks_emitted": self._tick_count,
            "started_at": self._started_at,
            "last_prices": {s: st.mid for s, st in self._states.items()},
        }
