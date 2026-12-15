# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The broker feed pipeline: poll every adapter, normalise, grade, store.

Off by default. :meth:`BrokerFeedPipeline.from_env` refuses to build unless
``BROKER_FEED_ENABLED`` is true, and the constructor refuses unless it is
told the feed is enabled. Nothing here places, changes or cancels an order:
adapters only see their broker through :class:`ReadOnlyBroker`, and nothing
in this package feeds the trading path or changes an existing risk gate.

One round (:meth:`run_once`):

1. read every mapped symbol from every adapter (adapters run concurrently;
   each read has a timeout);
2. a read that raises or times out marks that feed down (one SOURCE_DOWN
   event per outage, SOURCE_UP on recovery); other feeds carry on;
3. normalise to :class:`BrokerQuote`, grade with :class:`QualityEngine`,
   store every quote whatever its grade, fold GOOD ones into candles;
4. cross-check each symbol across independent feeds and store the result.

Errors are logged with the exception type only: payloads and broker objects
are never logged, so account numbers and keys cannot reach the logs.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Sequence

from .adapters import QuoteAdapter
from .candles import CandleBuilder
from .crosscheck import CrossChecker
from .normalize import normalise
from .quality import QualityEngine
from .store import FeedStore
from .types import UTC, CrossCheck, FeedEvent, FeedEventKind, QuoteQuality

logger = logging.getLogger(__name__)

_TRUE = {"1", "true", "yes", "on"}


class FeedDisabled(RuntimeError):
    """The broker feed is switched off (``BROKER_FEED_ENABLED`` is not true)."""


def feed_enabled() -> bool:
    return os.getenv("BROKER_FEED_ENABLED", "false").strip().lower() in _TRUE


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass
class RoundReport:
    quotes: int = 0
    good: int = 0
    suspect: int = 0
    rejected: int = 0
    events: list[FeedEvent] = field(default_factory=list)
    crosschecks: list[CrossCheck] = field(default_factory=list)
    down: list[str] = field(default_factory=list)


class BrokerFeedPipeline:
    def __init__(
        self,
        adapters: Sequence[QuoteAdapter],
        store: FeedStore,
        *,
        enabled: bool,
        quality: QualityEngine | None = None,
        crosscheck: CrossChecker | None = None,
        candles: CandleBuilder | None = None,
        read_timeout_s: float = 5.0,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        if not enabled:
            raise FeedDisabled("the broker feed is off; set BROKER_FEED_ENABLED=true to run it")
        ids = [a.feed_id for a in adapters]
        if len(ids) != len(set(ids)):
            raise ValueError("feed_id must be unique per adapter")
        self.adapters = list(adapters)
        self.store = store
        self.quality = quality or QualityEngine()
        self.crosscheck = crosscheck or CrossChecker()
        self.candles = candles or CandleBuilder()
        self.read_timeout_s = read_timeout_s
        self.clock = clock
        self._seq = {a.feed_id: store.max_seq(a.feed_id) for a in adapters}
        self._down: dict[str, bool] = {a.feed_id: False for a in adapters}

    @classmethod
    def from_env(cls, adapters: Sequence[QuoteAdapter], store: FeedStore | None = None, **kwargs) -> BrokerFeedPipeline:
        if not feed_enabled():
            raise FeedDisabled("the broker feed is off; set BROKER_FEED_ENABLED=true to run it")
        return cls(adapters, store or FeedStore(), enabled=True, **kwargs)

    def _next_seq(self, feed_id: str) -> int:
        self._seq[feed_id] += 1
        return self._seq[feed_id]

    def _emit(self, report: RoundReport, events: list[FeedEvent]) -> None:
        for e in events:
            self.store.write_event(e)
            report.events.append(e)

    async def _poll_adapter(self, adapter: QuoteAdapter, report: RoundReport, seen: set[str]) -> None:
        failure: str | None = None
        for raw in adapter.symbols.raw_symbols():
            try:
                fields = await asyncio.wait_for(adapter.read(raw), timeout=self.read_timeout_s)
            except TimeoutError:
                failure = f"read timed out after {self.read_timeout_s:.1f}s"
                break
            except Exception as exc:  # any adapter failure marks the feed down, nothing else
                failure = f"read failed: {type(exc).__name__}"
                break
            received = self.clock()
            if fields is None:
                continue
            quote, events = normalise(
                source=adapter.source,
                feed_id=adapter.feed_id,
                environment=adapter.environment,
                independent=adapter.independent,
                symbols=adapter.symbols,
                raw_symbol=raw,
                fields=fields,
                received_at=received,
                seq=self._next_seq(adapter.feed_id),
            )
            self._emit(report, events)
            if quote is None:
                continue
            graded, q_events = self.quality.assess(quote)
            self._emit(report, q_events)
            if self.store.write_quote(graded):
                report.quotes += 1
                if graded.quality is QuoteQuality.GOOD:
                    report.good += 1
                elif graded.quality is QuoteQuality.SUSPECT:
                    report.suspect += 1
                else:
                    report.rejected += 1
            self.crosscheck.observe(graded)
            for candle in self.candles.add(graded):
                self.store.write_candle(candle)
            seen.add(graded.symbol)

        now = self.clock()
        if failure is not None:
            report.down.append(adapter.feed_id)
            logger.warning("broker feed %s: %s", adapter.feed_id, failure)
            if not self._down[adapter.feed_id]:
                self._down[adapter.feed_id] = True
                self._emit(report, [FeedEvent(now, adapter.feed_id, None, FeedEventKind.SOURCE_DOWN, failure)])
        elif self._down[adapter.feed_id]:
            self._down[adapter.feed_id] = False
            self._emit(report, [FeedEvent(now, adapter.feed_id, None, FeedEventKind.SOURCE_UP, "reads answer again")])

    async def run_once(self) -> RoundReport:
        report = RoundReport()
        seen: set[str] = set()
        await asyncio.gather(*(self._poll_adapter(a, report, seen) for a in self.adapters))
        now = self.clock()
        for symbol in sorted(seen):
            check, events = self.crosscheck.check(symbol, now)
            self.store.write_crosscheck(check)
            report.crosschecks.append(check)
            self._emit(report, events)
        return report

    async def run(self, stop: asyncio.Event, interval_s: float = 1.0) -> None:
        while not stop.is_set():
            await self.run_once()
            try:
                await asyncio.wait_for(stop.wait(), timeout=interval_s)
            except TimeoutError:
                continue

    def status(self) -> dict[str, object]:
        return {
            "feeds": [a.describe() | {"down": self._down[a.feed_id]} for a in self.adapters],
            "store": self.store.counts(),
            "late_quotes": self.candles.late_quotes,
        }
