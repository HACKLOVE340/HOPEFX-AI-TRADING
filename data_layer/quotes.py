# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Shared quotes for UI, chart headers and the paper broker's feed.

Market reads never use broker seeds. Display reads may expose a clearly
labelled paper reference only in an explicitly safe paper deployment. A
reference is not a tick, not freshness evidence and not model trade evidence.
"""

from __future__ import annotations

import math
import os
import time
from dataclasses import asdict, dataclass
from typing import Any


def canonical_symbol(symbol: str) -> str:
    return symbol.replace("/", "").replace("_", "").replace("-", "").upper()


@dataclass(frozen=True)
class Quote:
    symbol: str
    timestamp: float
    bid: float
    ask: float
    mid: float
    source: str
    market_live: bool = True
    paper_only: bool = False

    @property
    def spread(self) -> float:
        return self.ask - self.bid

    def to_dict(self) -> dict[str, Any]:
        return {
            **asdict(self),
            "last": self.mid,
            "spread": self.spread,
            "age_s": round(max(0.0, time.time() - self.timestamp), 3),
            "stale": not self.market_live,
            "available": True,
        }


def fresh_quote(tick: Any, symbol: str) -> Quote | None:
    """Do not re-stamp stale caches, future ticks or instrument swaps."""
    if tick is None:
        return None
    try:
        requested = canonical_symbol(symbol)
        named = canonical_symbol(getattr(tick, "symbol", requested))
        if named != requested:
            return None
        timestamp = tick.timestamp
        timestamp = timestamp.timestamp() if hasattr(timestamp, "timestamp") else float(timestamp)
        bid, ask, mid = float(tick.bid), float(tick.ask), float(tick.mid)
        source = getattr(tick, "source", "unknown")
        source = str(getattr(source, "value", source))
        # Local UI fixtures may exercise feed plumbing, but must never cross
        # the shared quote boundary as an observed/live market price.
        if source.lower() == "synthetic_preview":
            return None
        if requested == "XAUUSD" and source.lower() in {"yahoo", "yfinance", "yahoo_chart", "gld", "gc=f"}:
            return None
        age = time.time() - timestamp
        max_age = float(os.getenv("DQE_STALE_THRESHOLD_S", "30"))
        if not all(math.isfinite(x) and x > 0 for x in (bid, ask, mid, timestamp)):
            return None
        if not bid <= mid <= ask or not -5 <= age <= max_age:
            return None
        paper = source in {"simulated", "paper_reference", "paper_cached"}
        return Quote(requested, timestamp, bid, ask, mid, source, not paper, paper)
    except (TypeError, ValueError, AttributeError, OverflowError):
        return None


def get_market_quote(symbol: str) -> Quote | None:
    """Observed quote: spot consensus, then configured multi-source feed."""
    symbol = canonical_symbol(symbol)
    if symbol == "XAUUSD":
        from data_layer.orchestrator import orchestrator

        quote = fresh_quote(orchestrator.get_latest_tick("XAU_USD"), symbol)
        if quote:
            return quote
    return get_multisource_quote(symbol)


def get_multisource_quote(symbol: str) -> Quote | None:
    """Read an already-running ingestion feed without calling the orchestrator."""
    symbol = canonical_symbol(symbol)
    # Do not initialise/start an ingestion singleton from a quote read.
    from data_feed import multi_source_feed as msf

    feed = msf._feed_instance
    if feed is not None:
        state = feed._states.get(symbol)
        if state and state.current_price and state.last_update:
            price = state.current_price
            half = max(price * 0.0001, 0.00001)
            quote = Quote(symbol, state.last_update.timestamp(), price - half, price + half, price, state.active_source)
            return fresh_quote(quote, symbol)
    return None


def get_display_quote(symbol: str, *, price_engine: Any | None = None, broker: Any | None = None) -> Quote | None:
    """Same observed quote as execution; else a non-live paper reference."""
    symbol = canonical_symbol(symbol)
    tick = price_engine.get_last_price(symbol) if price_engine else get_market_quote(symbol)
    quote = fresh_quote(tick, symbol)
    if quote:
        return quote
    from brokers.paper_trading import PaperTradingBroker

    if not isinstance(broker, PaperTradingBroker):
        return None
    if (
        os.getenv("PAPER_TRADING", "false").lower() != "true"
        or os.getenv("BROKER_TYPE", "paper").lower() != "paper"
        or os.getenv("LIVE_TRADING_ENABLED", "false").lower() == "true"
        or os.getenv("FEATURE_LIVE_TRADING", "false").lower() == "true"
    ):
        return None
    # Use the paper broker's actual reference/mark so an order estimate cannot
    # disagree with its base fill price. Do not re-stamp a cached market mark.
    marks = getattr(broker, "market_prices", {})
    price = next((v for k, v in marks.items() if canonical_symbol(k) == symbol), None)
    if price is None or not math.isfinite(price) or price <= 0:
        return None
    stamps = getattr(broker, "_price_timestamps", {})
    timestamp = next((v for k, v in stamps.items() if canonical_symbol(k) == symbol), broker._paper_reference_at)
    cached = symbol in getattr(broker, "_fed_symbols", set())
    half = 0.30 if symbol == "XAUUSD" else max(price * 0.0001, 0.00001)
    return Quote(
        symbol,
        timestamp,
        price - half,
        price + half,
        price,
        "paper_cached" if cached else "paper_reference",
        market_live=False,
        paper_only=True,
    )
