# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Build 1m to 1d candles from GOOD quotes, one series per feed.

Candles are built from each feed's own mids and never mix feeds. A candle is
complete only once a quote from a later bucket arrives, so nothing reads a
bar that is still forming as if it had closed. A quote older than the open
bucket (late) is counted and left out: a closed candle is never rewritten.
Buckets are UTC; the daily bar closes at 00:00 UTC, not the 17:00 New York
FX convention.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .types import UTC, BrokerQuote, QuoteQuality

TIMEFRAMES: dict[str, int] = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}


@dataclass
class Candle:
    feed_id: str
    symbol: str
    timeframe: str
    open_ts: datetime
    open: float
    high: float
    low: float
    close: float
    ticks: int
    complete: bool = False

    def update(self, mid: float) -> None:
        self.high = max(self.high, mid)
        self.low = min(self.low, mid)
        self.close = mid
        self.ticks += 1


def bucket_start(ts: datetime, seconds: int) -> datetime:
    epoch = int(ts.timestamp())
    return datetime.fromtimestamp(epoch - epoch % seconds, tz=UTC)


class CandleBuilder:
    def __init__(self, timeframes: tuple[str, ...] = tuple(TIMEFRAMES)) -> None:
        unknown = set(timeframes) - set(TIMEFRAMES)
        if unknown:
            raise ValueError(f"unknown timeframes: {sorted(unknown)}")
        self.timeframes = timeframes
        self._open: dict[tuple[str, str, str], Candle] = {}
        self._last_event: dict[tuple[str, str], datetime] = {}
        self.late_quotes = 0

    def add(self, quote: BrokerQuote) -> list[Candle]:
        """Fold a quote in; return the candles it completed."""
        if quote.quality is not QuoteQuality.GOOD or "duplicate" in quote.flags:
            return []
        series = (quote.feed_id, quote.symbol)
        last = self._last_event.get(series)
        if last is not None and quote.event_ts < last:
            self.late_quotes += 1
            return []
        self._last_event[series] = quote.event_ts
        done: list[Candle] = []
        for tf in self.timeframes:
            start = bucket_start(quote.event_ts, TIMEFRAMES[tf])
            key = (quote.feed_id, quote.symbol, tf)
            cur = self._open.get(key)
            if cur is None or start > cur.open_ts:
                if cur is not None:
                    cur.complete = True
                    done.append(cur)
                self._open[key] = Candle(
                    quote.feed_id, quote.symbol, tf, start, quote.mid, quote.mid, quote.mid, quote.mid, 1
                )
            else:
                cur.update(quote.mid)
        return done

    def open_candles(self) -> list[Candle]:
        return list(self._open.values())
