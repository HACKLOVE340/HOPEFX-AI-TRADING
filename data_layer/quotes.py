# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Shared quotes for UI, chart headers and the paper broker's feed.

Market reads never use broker seeds. Display reads may expose a clearly
labelled paper reference only in an explicitly safe paper deployment. A
reference is not a tick, not freshness evidence and not model trade evidence.
"""

from __future__ import annotations

import logging
import math
import os
import time
from dataclasses import asdict, dataclass
from typing import Callable

logger = logging.getLogger(__name__)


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

    def to_dict(self) -> dict:
        return {
            **asdict(self),
            "last": self.mid,
            "spread": self.spread,
            "age_s": round(max(0.0, time.time() - self.timestamp), 3),
            "stale": not self.market_live,
            "available": True,
        }


def fresh_quote(tick, symbol: str) -> Quote | None:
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


#: Quote readers published by a feed that is already running, keyed by name.
#:
#: This module used to reach into `data_feed.multi_source_feed._feed_instance` and
#: read a feed's private per-symbol state. That import is not a registered edge in
#: package_register.toml and runs the wrong way — the layer sits below the feed,
#: not above it — so the dependency is inverted: a feed publishes its own read
#: here, the composition root (`core`, which may import both packages) does the
#: wiring at startup, and a quote read still never constructs an ingestion
#: singleton to answer.
_LIVE_QUOTE_READERS: dict[str, Callable[[str], Quote | None]] = {}


def register_live_quote_reader(name: str, reader: Callable[[str], Quote | None]) -> None:
    """Publish a feed's quote read. Idempotent per name; called at startup."""
    _LIVE_QUOTE_READERS[name] = reader


def unregister_live_quote_reader(name: str) -> None:
    """Withdraw a feed's reader (shutdown, and tests that must see no feed)."""
    _LIVE_QUOTE_READERS.pop(name, None)


def get_multisource_quote(symbol: str) -> Quote | None:
    """Ask each running feed for a fresh quote; None when none can answer."""
    symbol = canonical_symbol(symbol)
    for name, reader in list(_LIVE_QUOTE_READERS.items()):
        try:
            quote = reader(symbol)
        except Exception as exc:  # a reader may never break a display read
            logger.warning("quotes: live reader %s failed for %s: %s", name, symbol, exc)
            continue
        fresh = fresh_quote(quote, symbol)
        if fresh:
            return fresh
    return None


def get_display_quote(symbol: str, *, price_engine=None, broker=None) -> Quote | None:
    """Same observed quote as execution; else a non-live paper reference."""
    symbol = canonical_symbol(symbol)
    # Same source as execution when an engine is passed, so the display cannot
    # disagree with what an order would use. An engine that cannot answer is not a
    # failure: `_FakeEngine` in the socket tests implements `get_status()` and
    # nothing else, and calling `.get_last_price` on it raised AttributeError out
    # of the broadcast loop instead of falling through to the paper reference.
    tick = None
    if price_engine is not None:
        reader = getattr(price_engine, "get_last_price", None)
        if callable(reader):
            try:
                tick = reader(symbol)
            except Exception as exc:
                logger.warning("quotes: price engine could not answer %s: %s", symbol, exc)
    else:
        tick = get_market_quote(symbol)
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
