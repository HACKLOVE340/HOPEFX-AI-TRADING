# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Broker feed pipeline for the internal data plant (directive 60, job 15).

Records live quotes from the platform's own broker connections (OANDA, IBKR,
MT5, Alpaca, ccxt, Binance, Bybit, paper) through one small read-only adapter
each, normalises them into one schema, grades them, stores every quote,
builds 1m to 1d candles per feed, cross-checks independent feeds and
replays deterministically. Off unless ``BROKER_FEED_ENABLED=true``.
See docs/ai/data-plant/BROKER_FEED.md.
"""

from .adapters import (
    ADAPTERS,
    AdapterError,
    AdapterUnsupported,
    AlpacaAdapter,
    BinanceAdapter,
    BybitAdapter,
    CCXTAdapter,
    IBKRAdapter,
    MT5Adapter,
    OandaAdapter,
    PaperAdapter,
    QuoteAdapter,
)
from .candles import TIMEFRAMES, Candle, CandleBuilder
from .crosscheck import CrossChecker
from .normalize import normalise, parse_source_time
from .pipeline import BrokerFeedPipeline, FeedDisabled, RoundReport, feed_enabled
from .quality import QualityConfig, QualityEngine
from .readonly import OrderPathBlocked, ReadOnlyBroker
from .replay import SEALED_FROM, LookAheadError, ReplayCursor, ReplayEngine, SealedWindowError
from .store import FeedStore
from .symbols import PLATFORM_SYMBOLS, SymbolMap, SymbolSpec
from .types import BrokerQuote, CrossCheck, FeedEvent, FeedEventKind, InstrumentClass, QuoteQuality

__all__ = [
    "ADAPTERS",
    "AdapterError",
    "AdapterUnsupported",
    "AlpacaAdapter",
    "BinanceAdapter",
    "BybitAdapter",
    "CCXTAdapter",
    "IBKRAdapter",
    "MT5Adapter",
    "OandaAdapter",
    "PaperAdapter",
    "QuoteAdapter",
    "TIMEFRAMES",
    "Candle",
    "CandleBuilder",
    "CrossChecker",
    "normalise",
    "parse_source_time",
    "BrokerFeedPipeline",
    "FeedDisabled",
    "RoundReport",
    "feed_enabled",
    "QualityConfig",
    "QualityEngine",
    "OrderPathBlocked",
    "ReadOnlyBroker",
    "SEALED_FROM",
    "LookAheadError",
    "ReplayCursor",
    "ReplayEngine",
    "SealedWindowError",
    "FeedStore",
    "PLATFORM_SYMBOLS",
    "SymbolMap",
    "SymbolSpec",
    "BrokerQuote",
    "CrossCheck",
    "FeedEvent",
    "FeedEventKind",
    "InstrumentClass",
    "QuoteQuality",
]
