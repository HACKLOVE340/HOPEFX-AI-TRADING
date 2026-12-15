# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Per-feed quality checks for broker quotes.

Each quote is graded against that feed's own recent history for that symbol:

* bad tick: non-finite or non-positive price, or ask below bid -> REJECTED
* clock skew: source time ahead of receipt beyond tolerance -> REJECTED;
  source time far behind receipt, or going backwards -> SUSPECT
* wide spread: spread above the instrument class limit -> SUSPECT
* outlier: mid jumps more than the class limit from the last good mid ->
  SUSPECT, unless the next quotes confirm the new level
* duplicate: the same quote again -> SUSPECT (kept, never counted in candles);
  a quote unchanged past ``stale_after_s`` raises one STALE event
* gap: no quote from the feed for ``gap_after_s`` -> GAP event

Only GOOD quotes build candles or enter cross-checks. Nothing here feeds the
trading path or loosens any existing gate.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from datetime import datetime

from .types import BrokerQuote, FeedEvent, FeedEventKind, InstrumentClass, QuoteQuality


def _class_limits(values: dict[InstrumentClass, float]) -> dict[InstrumentClass, float]:
    return dict(values)


@dataclass(frozen=True)
class QualityConfig:
    max_spread_bps: dict[InstrumentClass, float] = field(
        default_factory=lambda: _class_limits(
            {
                InstrumentClass.SPOT_FX: 20.0,
                InstrumentClass.SPOT_METAL: 50.0,
                InstrumentClass.CRYPTO: 50.0,
                InstrumentClass.EQUITY: 50.0,
                InstrumentClass.FUTURE: 20.0,
            }
        )
    )
    max_jump_bps: dict[InstrumentClass, float] = field(
        default_factory=lambda: _class_limits(
            {
                InstrumentClass.SPOT_FX: 100.0,
                InstrumentClass.SPOT_METAL: 200.0,
                InstrumentClass.CRYPTO: 500.0,
                InstrumentClass.EQUITY: 300.0,
                InstrumentClass.FUTURE: 200.0,
            }
        )
    )
    future_tolerance_s: float = 2.0
    max_source_lag_s: float = 30.0
    stale_after_s: float = 60.0
    gap_after_s: float = 30.0
    confirm_level_shift: int = 3


@dataclass
class _FeedState:
    last_received: datetime | None = None
    last_exchange: datetime | None = None
    last_prices: tuple[float | None, float | None, float] | None = None
    unchanged_since: datetime | None = None
    stale_reported: bool = False
    good_mid: float | None = None
    pending_shift: list[float] = field(default_factory=list)


def _finite_positive(*values: float | None) -> bool:
    return all(v is None or (math.isfinite(v) and v > 0) for v in values)


class QualityEngine:
    def __init__(self, config: QualityConfig | None = None) -> None:
        self.config = config or QualityConfig()
        self._state: dict[tuple[str, str], _FeedState] = {}

    def _st(self, quote: BrokerQuote) -> _FeedState:
        return self._state.setdefault((quote.feed_id, quote.symbol), _FeedState())

    def assess(self, quote: BrokerQuote) -> tuple[BrokerQuote, list[FeedEvent]]:
        cfg = self.config
        st = self._st(quote)
        now = quote.received_ts
        events: list[FeedEvent] = []
        flags = list(quote.flags)
        quality = QuoteQuality.GOOD

        def event(kind: FeedEventKind, detail: str) -> None:
            events.append(FeedEvent(now, quote.feed_id, quote.symbol, kind, detail))

        if st.last_received is not None:
            silent = (now - st.last_received).total_seconds()
            if silent > cfg.gap_after_s:
                event(FeedEventKind.GAP, f"no quote for {silent:.1f}s")

        # Bad tick: never usable.
        if not math.isfinite(quote.mid) or not _finite_positive(quote.bid, quote.ask, quote.mid):
            event(FeedEventKind.BAD_TICK, "non-finite or non-positive price")
            st.last_received = now
            return replace(quote, quality=QuoteQuality.REJECTED, flags=tuple(flags + ["bad_price"])), events
        if quote.bid is not None and quote.ask is not None and quote.ask < quote.bid:
            event(FeedEventKind.BAD_TICK, "ask below bid")
            st.last_received = now
            return replace(quote, quality=QuoteQuality.REJECTED, flags=tuple(flags + ["crossed"])), events

        # Clock checks against the source's own time.
        if quote.exchange_ts is not None:
            ahead = (quote.exchange_ts - now).total_seconds()
            if ahead > cfg.future_tolerance_s:
                event(FeedEventKind.CLOCK_SKEW, f"source time {ahead:.1f}s ahead of receipt")
                st.last_received = now
                return (
                    replace(quote, quality=QuoteQuality.REJECTED, flags=tuple(flags + ["future_time"])),
                    events,
                )
            if -ahead > cfg.max_source_lag_s:
                event(FeedEventKind.CLOCK_SKEW, f"source time {-ahead:.1f}s behind receipt")
                flags.append("source_lag")
                quality = QuoteQuality.SUSPECT
            if st.last_exchange is not None and quote.exchange_ts < st.last_exchange:
                event(FeedEventKind.CLOCK_SKEW, "source time went backwards")
                flags.append("time_went_back")
                quality = QuoteQuality.SUSPECT

        # Duplicates and stale feeds.
        prices = (quote.bid, quote.ask, quote.mid)
        same_time = quote.exchange_ts is None or quote.exchange_ts == st.last_exchange
        if st.last_prices == prices and same_time:
            flags.append("duplicate")
            quality = QuoteQuality.SUSPECT
            if st.unchanged_since is None:
                st.unchanged_since = st.last_received or now
            held = (now - st.unchanged_since).total_seconds()
            if held > cfg.stale_after_s and not st.stale_reported:
                event(FeedEventKind.STALE, f"quote unchanged for {held:.1f}s")
                st.stale_reported = True
        else:
            st.unchanged_since = None
            st.stale_reported = False

        # Spread.
        spread = quote.spread
        if spread is not None and quote.mid > 0:
            spread_bps = spread / quote.mid * 1e4
            if spread_bps > cfg.max_spread_bps.get(quote.instrument_class, math.inf):
                event(FeedEventKind.WIDE_SPREAD, f"spread {spread_bps:.1f} bps")
                flags.append("wide_spread")
                quality = QuoteQuality.SUSPECT

        # Outliers against the last good mid; a confirmed level shift is accepted.
        if quality is QuoteQuality.GOOD and st.good_mid is not None and "duplicate" not in flags:
            jump_bps = abs(quote.mid - st.good_mid) / st.good_mid * 1e4
            limit = cfg.max_jump_bps.get(quote.instrument_class, math.inf)
            if jump_bps > limit:
                near = [m for m in st.pending_shift if abs(quote.mid - m) / m * 1e4 <= limit]
                st.pending_shift = near + [quote.mid]
                if len(st.pending_shift) >= cfg.confirm_level_shift:
                    flags.append("level_shift_confirmed")
                    st.pending_shift = []
                else:
                    event(FeedEventKind.OUTLIER, f"mid moved {jump_bps:.0f} bps from last good")
                    flags.append("outlier")
                    quality = QuoteQuality.SUSPECT
            else:
                st.pending_shift = []

        if quality is QuoteQuality.GOOD:
            st.good_mid = quote.mid
        st.last_received = now
        st.last_prices = prices
        if quote.exchange_ts is not None and (st.last_exchange is None or quote.exchange_ts > st.last_exchange):
            st.last_exchange = quote.exchange_ts
        return replace(quote, quality=quality, flags=tuple(flags)), events
