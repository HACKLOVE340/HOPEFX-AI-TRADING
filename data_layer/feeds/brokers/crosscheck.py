# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Cross-check independent broker feeds against each other, per symbol.

No composite price is built here. The check keeps each feed's latest GOOD
mid, drops any older than ``max_age_s`` at check time, and reports the widest
gap between any two independent feeds in basis points. A paper feed, which
re-serves another feed, never counts. Disagreement above the class limit is
a DISAGREEMENT event naming every feed's own mid.
"""

from __future__ import annotations

import math
from datetime import datetime

from .types import BrokerQuote, CrossCheck, FeedEvent, FeedEventKind, InstrumentClass, QuoteQuality

DEFAULT_DISAGREE_BPS: dict[InstrumentClass, float] = {
    InstrumentClass.SPOT_FX: 10.0,
    InstrumentClass.SPOT_METAL: 25.0,
    InstrumentClass.CRYPTO: 40.0,
    InstrumentClass.EQUITY: 25.0,
    InstrumentClass.FUTURE: 10.0,
}


class CrossChecker:
    def __init__(self, max_age_s: float = 10.0, disagree_bps: dict[InstrumentClass, float] | None = None) -> None:
        self.max_age_s = max_age_s
        self.disagree_bps = dict(disagree_bps or DEFAULT_DISAGREE_BPS)
        self._latest: dict[str, dict[str, BrokerQuote]] = {}

    def observe(self, quote: BrokerQuote) -> None:
        if quote.quality is not QuoteQuality.GOOD or not quote.independent:
            return
        if "duplicate" in quote.flags:
            return
        self._latest.setdefault(quote.symbol, {})[quote.feed_id] = quote

    def check(self, symbol: str, now: datetime) -> tuple[CrossCheck, list[FeedEvent]]:
        fresh = {
            feed: q
            for feed, q in self._latest.get(symbol, {}).items()
            if 0 <= (now - q.received_ts).total_seconds() <= self.max_age_s
        }
        mids = {feed: q.mid for feed, q in sorted(fresh.items())}
        if not mids:
            return CrossCheck(now, symbol, {}, None, "no_data"), []
        if len(mids) == 1:
            return CrossCheck(now, symbol, mids, None, "single_source"), []
        lo, hi = min(mids.values()), max(mids.values())
        dev = (hi - lo) / lo * 1e4 if lo > 0 else math.inf
        klass = next(iter(fresh.values())).instrument_class
        if dev > self.disagree_bps.get(klass, math.inf):
            detail = ", ".join(f"{feed}={mid:.6g}" for feed, mid in mids.items())
            event = FeedEvent(now, "crosscheck", symbol, FeedEventKind.DISAGREEMENT, f"{dev:.1f} bps: {detail}")
            return CrossCheck(now, symbol, mids, dev, "disagree"), [event]
        return CrossCheck(now, symbol, mids, dev, "agree"), []

    def symbols(self) -> list[str]:
        return sorted(self._latest)
