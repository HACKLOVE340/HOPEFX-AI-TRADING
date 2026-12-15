# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Typed records of the broker feed pipeline (the data plant's broker feed).

A :class:`BrokerQuote` is one observation from one broker connection. It is
never merged with another source's quote: candles, quality and cross-checks
are kept per source, and the cross-check reports disagreement rather than
building a composite price.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

UTC = timezone.utc


class InstrumentClass(StrEnum):
    """Instrument classes kept apart so one can never be read as another.

    A spot metal quote, a futures quote and a crypto pair with a stablecoin
    quote currency are different instruments even when the name looks alike.
    """

    SPOT_METAL = "spot_metal"
    SPOT_FX = "spot_fx"
    CRYPTO = "crypto"
    EQUITY = "equity"
    FUTURE = "future"


class QuoteQuality(StrEnum):
    GOOD = "good"
    SUSPECT = "suspect"  # stored and visible, never used for candles
    REJECTED = "rejected"  # stored for audit, never used for anything else


class FeedEventKind(StrEnum):
    SOURCE_DOWN = "source_down"
    SOURCE_UP = "source_up"
    GAP = "gap"
    STALE = "stale"
    BAD_TICK = "bad_tick"
    OUTLIER = "outlier"
    WIDE_SPREAD = "wide_spread"
    CLOCK_SKEW = "clock_skew"
    DUPLICATE = "duplicate"
    UNMAPPED_SYMBOL = "unmapped_symbol"
    DISAGREEMENT = "disagreement"


@dataclass(frozen=True)
class RawQuote:
    """What an adapter read, before normalisation. ``payload`` is never logged."""

    source: str
    raw_symbol: str
    payload: dict[str, Any]
    received_at: datetime


@dataclass(frozen=True)
class BrokerQuote:
    source: str
    feed_id: str  # operator-chosen label for the connection, never an account id
    environment: str  # live | practice | testnet | paper
    independent: bool  # False for feeds that re-serve another feed (paper)
    symbol: str  # canonical, e.g. XAUUSD
    raw_symbol: str
    instrument_class: InstrumentClass
    bid: float | None
    ask: float | None
    mid: float
    received_ts: datetime  # local receipt time, UTC
    exchange_ts: datetime | None  # the source's own time, UTC, when it sent one
    seq: int  # per (feed_id) monotonic sequence assigned at receipt
    bid_size: float | None = None
    ask_size: float | None = None
    last: float | None = None
    volume: float | None = None
    quality: QuoteQuality = QuoteQuality.GOOD
    flags: tuple[str, ...] = field(default=())

    @property
    def event_ts(self) -> datetime:
        """The time the price applied: the source's time when sent, else receipt."""
        return self.exchange_ts or self.received_ts

    @property
    def spread(self) -> float | None:
        if self.bid is None or self.ask is None:
            return None
        return self.ask - self.bid


@dataclass(frozen=True)
class FeedEvent:
    ts: datetime
    feed_id: str
    symbol: str | None
    kind: FeedEventKind
    detail: str


@dataclass(frozen=True)
class CrossCheck:
    """Agreement between independent sources for one symbol at one time.

    No composite price is formed. ``max_deviation_bps`` is the widest gap
    between any two sources' mids; ``mids`` lists each feed's own mid.
    """

    ts: datetime
    symbol: str
    mids: dict[str, float]
    max_deviation_bps: float | None
    status: str  # agree | disagree | single_source | no_data
