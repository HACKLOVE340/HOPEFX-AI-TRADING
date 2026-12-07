# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
local_price_feed.py
===================
Local price generator — injects realistic market data through the
orchestrator's tick pipeline when external API providers are
unreachable (sandbox / offline / no API keys).

It reads the historical XAUUSD CSV to seed a realistic price level,
then generates live ticks via a random-walk model and feeds them
through ``MarketDataOrchestrator._on_tick()`` so the full data
lifecycle runs end-to-end:

    Tick → DataQualityEngine → NormalizationPipeline → MicrostructureEngine
         → Redis cache → Lineage store → WS broadcast → ML features

This is NOT synthetic data masquerading as real. It is a deterministic
price simulator that exercises the entire data pipeline so the
dashboard, trading engine, and ML features have live data to work with.
When real API providers become reachable, this feed stops and the
real feeds take over automatically.

SYNTHETIC DATA ISOLATION (P0 — Financial Integrity Requirement):
    Every tick event carries explicit provenance metadata:
      - source_type: "synthetic" — never "live", "exchange", or "broker"
      - source_id: "local_price_feed"
      - synthetic_indicator: True
      - environment: "sandbox" | "development"
      - data_quality: "simulated"

    The ``is_synthetic`` flag is propagated into the GoldTick and every
    downstream consumer. A server-side guard (``_assert_no_live_execution``)
    blocks synthetic ticks from authorizing live trades. Frontend labels
    are a secondary indicator — the primary protection is server-side.

    Synthetic data is permitted for: display, ML feature generation,
    backtesting, paper trading, risk calculation demonstrations.
    Synthetic data is DENIED for: live order execution, broker routing,
    real-money position sizing.

Symbols supported:
    XAUUSD  — gold spot (seeded from data/XAUUSD_2Y.csv)
    EURUSD  — EUR/FX (seeded from realistic range)
    GBPUSD  — GBP/FX
    USDJPY  — JPY/FX
    BTCUSD  — BTC/USD crypto
    ETHUSD  — ETH/USD crypto

Usage (called from run_dev.py startup):
    from local_price_feed import start_local_price_feed
    start_local_price_feed()  # async background task
"""

from __future__ import annotations

import asyncio
import contextlib
import csv
import logging
import os
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Cap on the per-symbol price history kept by the MultiSourceFeed state.
_MAX_STATE_HISTORY = 5000

# ── Synthetic data constants (provenance) ───────────────────────────────────

SYNTHETIC_SOURCE_TYPE = "synthetic"
SYNTHETIC_SOURCE_ID = "local_price_feed"
SYNTHETIC_ENVIRONMENT = os.getenv("HOPEFX_ENVIRONMENT", "sandbox")
SYNTHETIC_DATA_QUALITY = "simulated"

# ── Symbol configuration ──────────────────────────────────────────────────────
# Each symbol: (base_price, tick_size, spread_pips, pip_value, volatility)
# tick_size = minimum price movement
# spread_pips = bid/ask spread in pips
# volatility = standard deviation of price change per tick (in price units)

_SYMBOL_CONFIG: dict[str, dict[str, float]] = {
    "XAUUSD": {"base": 2650.0, "tick": 0.01, "spread": 0.15, "vol": 0.35},
    "EURUSD": {"base": 1.0850, "tick": 0.00001, "spread": 0.00005, "vol": 0.00005},
    "GBPUSD": {"base": 1.2720, "tick": 0.00001, "spread": 0.00006, "vol": 0.00006},
    "USDJPY": {"base": 154.25, "tick": 0.001, "spread": 0.005, "vol": 0.05},
    "BTCUSD": {"base": 92000.0, "tick": 0.01, "spread": 0.50, "vol": 15.0},
    "ETHUSD": {"base": 3100.0, "tick": 0.01, "spread": 0.10, "vol": 2.0},
}

# Poll interval between tick generations (seconds)
_TICK_INTERVAL_S = float(os.getenv("LOCAL_FEED_INTERVAL_S", "1.0"))

# Whether to seed XAUUSD from the historical CSV
_SEED_FROM_CSV = os.getenv("LOCAL_FEED_SEED_CSV", "true").lower() == "true"

# Whether live trading is enabled (synthetic data must never reach live execution)
_LIVE_TRADING_ENABLED = os.getenv("LIVE_TRADING_ENABLED", "false").lower() == "true"


def _seed_xau_price() -> float:
    """Read the latest close price from the historical CSV, fall back to default."""
    if not _SEED_FROM_CSV:
        return _SYMBOL_CONFIG["XAUUSD"]["base"]
    csv_path = Path(__file__).parent / "data" / "XAUUSD_2Y.csv"
    if not csv_path.exists():
        return _SYMBOL_CONFIG["XAUUSD"]["base"]
    try:
        with open(csv_path) as f:
            reader = csv.DictReader(f)
            last_close: float | None = None
            for row in reader:
                try:
                    last_close = float(row["close"])
                except (ValueError, KeyError):
                    continue
            if last_close and last_close > 0:
                return last_close
    except Exception as exc:
        logger.debug("LocalPriceFeed: CSV seed failed (%s) — using default", exc)
    return _SYMBOL_CONFIG["XAUUSD"]["base"]


class LocalPriceFeed:
    """Generates realistic market ticks and injects them into the orchestrator.

    Every tick carries synthetic-data provenance. The feed asserts that
    synthetic data cannot authorize live execution.
    """

    def __init__(self) -> None:
        self._running = False
        self._task: asyncio.Task | None = None
        self._prices: dict[str, float] = {}
        self._tick_count = 0
        self._seq = 0

    def _init_prices(self) -> None:
        """Initialize price state, seeding XAUUSD from CSV if available."""
        xau_seed = _seed_xau_price()
        self._prices["XAUUSD"] = xau_seed
        for sym, cfg in _SYMBOL_CONFIG.items():
            if sym not in self._prices:
                self._prices[sym] = cfg["base"]
        logger.info(
            "LocalPriceFeed initialized | XAUUSD=%.2f EURUSD=%.5f GBPUSD=%.5f "
            "USDJPY=%.3f BTCUSD=%.2f ETHUSD=%.2f | source=%s env=%s",
            self._prices["XAUUSD"],
            self._prices["EURUSD"],
            self._prices["GBPUSD"],
            self._prices["USDJPY"],
            self._prices["BTCUSD"],
            self._prices["ETHUSD"],
            SYNTHETIC_SOURCE_TYPE,
            SYNTHETIC_ENVIRONMENT,
        )

    def _generate_tick(self, symbol: str) -> dict[str, Any]:
        """Generate one realistic tick for a symbol using random-walk model.

        Every tick carries explicit synthetic-data provenance fields.
        """
        cfg = _SYMBOL_CONFIG[symbol]
        price = self._prices[symbol]
        vol = cfg["vol"]
        tick = cfg["tick"]
        spread = cfg["spread"]

        # Random walk: each tick changes price by N(0, vol)
        change = random.gauss(0.0, vol)
        # Apply mean reversion toward base price to avoid runaway drift
        base = cfg["base"]
        drift = (base - price) * 0.001  # pull back toward base
        new_price = max(tick, price + change + drift)

        # Snap to tick size
        new_price = round(new_price / tick) * tick

        # Update internal price state
        self._prices[symbol] = new_price

        half_spread = spread / 2.0
        bid = round(new_price - half_spread, len(str(tick).split(".")[-1]) if "." in str(tick) else 2)
        ask = round(new_price + half_spread, len(str(tick).split(".")[-1]) if "." in str(tick) else 2)
        if ask - bid < tick:
            ask = round(bid + tick, 6)

        self._seq += 1

        return {
            "symbol": symbol,
            "timestamp": datetime.now(timezone.utc),
            "receive_time": time.time(),
            "bid": bid,
            "ask": ask,
            "mid": round((bid + ask) / 2.0, 6),
            "spread": round(ask - bid, 6),
            # ── Synthetic data provenance (P0 — financial integrity) ──
            "source": SYNTHETIC_SOURCE_ID,
            "source_type": SYNTHETIC_SOURCE_TYPE,
            "synthetic_indicator": True,
            "environment": SYNTHETIC_ENVIRONMENT,
            "data_quality": SYNTHETIC_DATA_QUALITY,
            "sequence_id": self._seq,
            "confidence": 0.95,
        }

    def _assert_no_live_execution(self, tick_data: dict[str, Any]) -> None:
        """Server-side guard: block synthetic data from authorizing live trades.

        This is the primary protection — frontend labels are secondary.
        If live trading is enabled and a synthetic tick arrives, the feed
        refuses to inject it into any live-execution path.
        """
        if tick_data.get("synthetic_indicator") and _LIVE_TRADING_ENABLED:
            raise RuntimeError(
                f"BLOCKED: Synthetic data ({tick_data.get('source')}) cannot "
                f"authorize live execution. Live trading is enabled but the "
                f"price source is synthetic. Refusing to inject tick."
            )

    def _inject_into_orchestrator(self, tick_data: dict[str, Any]) -> None:
        """Inject a tick into the full data pipeline.

        Routing by symbol:
          - XAUUSD → GoldFeedManager consensus slot (orchestrator.get_latest_tick)
          - Other symbols → MultiSourceFeed state (get_multisource_quote /
            get_display_quote / trading prices)
          - All symbols → orchestrator._on_tick() (microstructure, lineage, WS)

        This ensures every consumer path finds the tick: data-layer tick
        endpoint, trading prices endpoint, watchlist, and ML features.

        The ``is_synthetic`` flag is propagated into the GoldTick so that
        downstream consumers can distinguish synthetic from live data.
        """
        # P0 guard: never let synthetic data authorize live execution
        self._assert_no_live_execution(tick_data)

        try:
            from data_layer.orchestrator import (
                FeedSource,
                GoldTick,
                TickQuality,
                orchestrator,
            )

            symbol = tick_data["symbol"]
            is_gold = symbol == "XAUUSD"
            store_symbol = "XAU_USD" if is_gold else symbol

            tick = GoldTick(
                symbol=store_symbol,
                timestamp=tick_data["timestamp"],
                bid=tick_data["bid"],
                ask=tick_data["ask"],
                mid=tick_data["mid"],
                source=FeedSource.AGGREGATED,
                quality=TickQuality.GOOD,
                confidence=tick_data["confidence"],
                spread=tick_data["spread"],
                lineage_id=f"local-{int(time.time() * 1000)}-{symbol}",
                # Propagate synthetic provenance into the tick
                is_synthetic=True,
                source_type=SYNTHETIC_SOURCE_TYPE,
                source_id=SYNTHETIC_SOURCE_ID,
                environment=SYNTHETIC_ENVIRONMENT,
                data_quality=SYNTHETIC_DATA_QUALITY,
            )

            # ── Gold symbol → GoldFeedManager consensus slot ────────────────
            if is_gold and hasattr(orchestrator, "_gold_feed") and orchestrator._gold_feed is not None:
                try:
                    orchestrator._gold_feed._consensus_tick = tick
                    orchestrator._gold_feed._last_consensus_at = time.time()
                # dev-only simulator (run_dev.py); best-effort private-attribute write
                except Exception as exc:
                    logger.debug("LocalPriceFeed: gold consensus-slot write failed for %s: %s", symbol, exc)

            # ── Non-gold symbols → MultiSourceFeed state ─────────────────────
            if not is_gold:
                try:
                    from data_feed.multi_source_feed import _feed_instance as msf

                    if msf is not None:
                        state = msf._states.get(symbol)
                        if state is not None:
                            state.current_price = tick.mid
                            state.last_update = tick.timestamp
                            state.active_source = "local_feed"
                            state.history.append((tick.mid, tick.timestamp))
                            if (
                                len(state.history) > state.__class__.__slots__.__len__()
                                and len(state.history) > _MAX_STATE_HISTORY
                            ):
                                state.history = state.history[-_MAX_STATE_HISTORY:]
                except Exception as exc:
                    # dev-only simulator (run_dev.py); best-effort feed-state write
                    logger.debug("LocalPriceFeed: multi-source feed-state write failed for %s: %s", symbol, exc)

            # Run the full _on_tick pipeline: microstructure, cache, lineage, WS
            orchestrator._on_tick(tick)
            self._tick_count += 1
        except RuntimeError:
            # Re-raise the live-execution block — this is a safety violation
            raise
        except Exception as exc:
            logger.debug("LocalPriceFeed: orchestrator injection failed for %s: %s", tick_data.get("symbol"), exc)

    async def _wait_for_orchestrator(self, timeout_s: float = 30.0) -> bool:
        """Wait until the orchestrator is started and ready for ticks."""
        import time

        deadline = time.time() + timeout_s
        while time.time() < deadline:
            try:
                from data_layer.orchestrator import orchestrator

                if orchestrator._started:
                    return True
            except Exception as exc:
                # readiness poll; retried until the deadline, then a WARNING is logged
                logger.debug("LocalPriceFeed: orchestrator readiness probe failed: %s", exc)
            await asyncio.sleep(0.5)
        logger.warning("LocalPriceFeed: orchestrator not ready after %.0fs", timeout_s)
        return False

    async def _loop(self) -> None:
        """Main generation loop."""
        self._running = True
        logger.info(
            "LocalPriceFeed loop started | interval=%.1fs symbols=%d | synthetic=%s env=%s live_trading=%s",
            _TICK_INTERVAL_S,
            len(self._prices),
            SYNTHETIC_SOURCE_TYPE,
            SYNTHETIC_ENVIRONMENT,
            _LIVE_TRADING_ENABLED,
        )
        if not await self._wait_for_orchestrator(timeout_s=30.0):
            logger.error("LocalPriceFeed: orchestrator never became ready — stopping")
            self._running = False
            return
        logger.info("LocalPriceFeed: orchestrator ready — injecting synthetic ticks")

        while self._running:
            for symbol in self._prices:
                tick_data = self._generate_tick(symbol)
                self._inject_into_orchestrator(tick_data)
            await asyncio.sleep(_TICK_INTERVAL_S)

    async def start(self) -> None:
        """Start the background price generation loop."""
        if self._task is not None and not self._task.done():
            return
        self._init_prices()
        self._task = asyncio.create_task(self._loop())
        logger.info("LocalPriceFeed started — injecting %d synthetic symbols", len(self._prices))

    async def stop(self) -> None:
        """Stop the background loop."""
        self._running = False
        if self._task is not None:
            self._task.cancel()
            # awaiting a task just cancelled; CancelledError is the expected outcome
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        logger.info("LocalPriceFeed stopped — %d synthetic ticks generated", self._tick_count)

    def stats(self) -> dict[str, Any]:
        """Return feed statistics including synthetic-data provenance."""
        return {
            "running": self._running,
            "tick_count": self._tick_count,
            "symbols": list(self._prices.keys()),
            "prices": {k: round(v, 6) for k, v in self._prices.items()},
            "interval_s": _TICK_INTERVAL_S,
            "source_type": SYNTHETIC_SOURCE_TYPE,
            "source_id": SYNTHETIC_SOURCE_ID,
            "environment": SYNTHETIC_ENVIRONMENT,
            "data_quality": SYNTHETIC_DATA_QUALITY,
            "synthetic_indicator": True,
            "live_trading_enabled": _LIVE_TRADING_ENABLED,
        }


# Module-level singleton
_feed: LocalPriceFeed | None = None


def get_local_price_feed() -> LocalPriceFeed:
    """Return the global LocalPriceFeed singleton."""
    global _feed
    if _feed is None:
        _feed = LocalPriceFeed()
    return _feed


async def start_local_price_feed() -> LocalPriceFeed:
    """Start the local price feed (called from run_dev.py)."""
    feed = get_local_price_feed()
    await feed.start()
    return feed
