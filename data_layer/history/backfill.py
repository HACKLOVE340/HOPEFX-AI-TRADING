# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Pull a broker's history into our own store, back to the broker's first bar.

For each (source, symbol, timeframe) the backfill does three things, saving
its place after every request so a stopped run resumes where it stopped:

1. **Forward:** from the newest stored bar up to now.
2. **Backward:** from the oldest stored bar (or now) one window at a time,
   until the broker returns nothing for ``empty_windows_to_stop`` windows in a
   row; then it records that the broker's start has been reached.
3. **Gaps:** re-asks the broker for each gap it finds in what is stored.

A read that raises stops that series and records nothing as "no data": an
outage must never be mistaken for the start of history. The broker connection
is only read; the store never depends on it, so once bars are stored they stay
when the broker is removed.

Off by default: :meth:`Backfiller.from_env` refuses unless
``BAR_BACKFILL_ENABLED=true``. Nothing in app startup calls it.
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from .gaps import find_gaps
from .model import Timeframe, approx_span, floor_open, step
from .sources import HistorySource, SourceError
from .store import BackfillState, HistoryStore

logger = logging.getLogger(__name__)


class BackfillDisabled(RuntimeError):
    pass


@dataclass
class SeriesReport:
    source: str
    symbol: str
    timeframe: str
    added: int = 0
    duplicates: int = 0
    conflicts: int = 0
    refused: int = 0
    requests: int = 0
    earliest: datetime | None = None
    latest: datetime | None = None
    earliest_reached: bool = False
    gaps_left: int = 0
    error: str | None = None

    def _take(self, result) -> None:
        self.added += result.added
        self.duplicates += result.duplicates
        self.conflicts += result.conflicts
        self.refused += result.refused


@dataclass
class Backfiller:
    store: HistoryStore
    empty_windows_to_stop: int = 3
    session_for: Callable[[str], str] = field(default=lambda symbol: "24x7")
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    max_requests_per_series: int = 100_000

    @classmethod
    def from_env(cls, store: HistoryStore | None = None, **kwargs) -> Backfiller:
        if os.getenv("BAR_BACKFILL_ENABLED", "").strip().lower() not in ("1", "true", "yes", "on"):
            raise BackfillDisabled("broker history backfill is off; set BAR_BACKFILL_ENABLED=true to run it")
        return cls(store or HistoryStore(), **kwargs)

    async def run(
        self,
        source: HistorySource,
        symbols: dict[str, str],
        timeframes: Iterable[Timeframe | str],
        recheck_earliest: bool = False,
    ) -> list[SeriesReport]:
        """``symbols`` maps our canonical symbol to the broker's own name for it."""
        reports: list[SeriesReport] = []
        for symbol, raw in symbols.items():
            for name in timeframes:
                tf = Timeframe.parse(name)
                if tf not in source.timeframes:
                    continue
                reports.append(await self.run_series(source, symbol, raw, tf, recheck_earliest))
        return reports

    async def run_series(
        self, source: HistorySource, symbol: str, raw: str, tf: Timeframe, recheck_earliest: bool = False
    ) -> SeriesReport:
        rep = SeriesReport(source.name, symbol, tf.value)
        try:
            await self._forward(source, symbol, raw, tf, rep)
            await self._backward(source, symbol, raw, tf, rep, recheck_earliest)
            await self._fill_gaps(source, symbol, raw, tf, rep)
        except SourceError as exc:
            rep.error = str(exc)
            logger.error("history backfill stopped for %s %s %s: %s", source.name, symbol, tf.value, exc)
        bounds = self.store.bounds(source.name, symbol, tf)
        if bounds:
            rep.earliest, rep.latest = bounds
        rep.earliest_reached = self.store.state(source.name, symbol, tf).earliest_reached
        rep.gaps_left = len(find_gaps(self.store.bars(symbol, tf, source=source.name), tf, self.session_for(symbol)))
        return rep

    async def _ask(self, source, symbol, raw, tf, start, end, rep):
        if rep.requests >= self.max_requests_per_series:
            raise SourceError(f"request budget of {self.max_requests_per_series} used up")
        if rep.requests:
            await self.sleep(source.min_interval_s)
        rep.requests += 1
        bars = await source.fetch(symbol, raw, tf, start, end)
        rep._take(self.store.write(bars))
        return bars

    async def _forward(self, source, symbol, raw, tf, rep) -> None:
        bounds = self.store.bounds(source.name, symbol, tf)
        if bounds is None:
            return
        # The bar that contains "now" is still forming; stop before it.
        stop = floor_open(self.now(), tf)
        cursor = step(bounds[1], tf)
        while cursor < stop:
            end = min(cursor + approx_span(tf, source.bars_per_request(tf)), stop)
            bars = await self._ask(source, symbol, raw, tf, cursor, end, rep)
            cursor = step(bars[-1].open_time, tf) if bars else end

    async def _backward(self, source, symbol, raw, tf, rep, recheck: bool) -> None:
        state = self.store.state(source.name, symbol, tf)
        if state.earliest_reached and not recheck:
            return
        bounds = self.store.bounds(source.name, symbol, tf)
        stop = floor_open(self.now(), tf)
        cursor = state.backward_cursor or (bounds[0] if bounds else stop)
        if bounds and bounds[0] < cursor:
            cursor = bounds[0]
        empty = 0 if recheck else state.empty_windows
        while empty < self.empty_windows_to_stop:
            start = cursor - approx_span(tf, source.bars_per_request(tf))
            if start.year < 1971:
                break
            bars = await self._ask(source, symbol, raw, tf, start, cursor, rep)
            # The whole window has been asked for, so continue below its start.
            empty = 0 if bars else empty + 1
            cursor = start
            self.store.save_state(source.name, symbol, tf, BackfillState(cursor, False, empty))
        self.store.save_state(source.name, symbol, tf, BackfillState(cursor, True, empty))

    async def _fill_gaps(self, source, symbol, raw, tf, rep) -> None:
        for gap in find_gaps(self.store.bars(symbol, tf, source=source.name), tf, self.session_for(symbol)):
            cursor = gap.start
            while cursor < gap.end:
                end = min(cursor + approx_span(tf, source.bars_per_request(tf)), gap.end)
                await self._ask(source, symbol, raw, tf, cursor, end, rep)
                cursor = end
