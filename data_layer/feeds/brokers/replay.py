# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Deterministic replay of stored broker quotes, with a look-ahead guard.

Replay yields quotes in the store's fixed order (receipt time, feed,
sequence), with their original source and receipt times untouched. Two
replays of the same range yield the same quotes in the same order.

:class:`ReplayCursor` is what a consumer reads during replay: it only
answers from quotes already replayed, so code under test cannot see a price
from after the moment being replayed.

Research use is guarded: the platform's sealed test window starts
2024-07-10 (``ml.benchmark.data.FROZEN_TEST_START``), and every quote this
plant records live falls inside it. A ``purpose="research"`` replay must end
before that date; ``purpose="operations"`` (quality review, charts,
diagnostics) has no date limit.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Iterator

from .store import FeedStore
from .types import UTC, BrokerQuote, QuoteQuality

#: Kept equal to ``ml.benchmark.data.FROZEN_TEST_START`` by a test (no ml import here).
SEALED_FROM = date(2024, 7, 10)
PURPOSES = ("operations", "research")


class SealedWindowError(PermissionError):
    """A research replay asked for data inside the sealed test window."""


class LookAheadError(RuntimeError):
    """A consumer asked the cursor for a time after the replay position."""


class ReplayCursor:
    def __init__(self) -> None:
        self.position: datetime | None = None
        self._latest: dict[tuple[str, str], BrokerQuote] = {}

    def _advance(self, quote: BrokerQuote) -> None:
        self.position = quote.received_ts
        if quote.quality is QuoteQuality.GOOD:
            self._latest[(quote.symbol, quote.feed_id)] = quote

    def latest(self, symbol: str, feed_id: str | None = None, *, as_of: datetime | None = None) -> BrokerQuote | None:
        """The newest GOOD quote received at or before the replay position."""
        if as_of is not None and self.position is not None and as_of > self.position:
            raise LookAheadError(f"asked for {as_of.isoformat()} at replay position {self.position.isoformat()}")
        found = [q for (sym, feed), q in self._latest.items() if sym == symbol and (feed_id is None or feed == feed_id)]
        if not found:
            return None
        return max(found, key=lambda q: (q.received_ts, q.feed_id, q.seq))


class ReplayEngine:
    def __init__(
        self,
        store: FeedStore,
        *,
        purpose: str,
        since: datetime | None = None,
        until: datetime | None = None,
        symbol: str | None = None,
    ) -> None:
        if purpose not in PURPOSES:
            raise ValueError(f"purpose must be one of {PURPOSES}")
        if purpose == "research":
            seal = datetime.combine(SEALED_FROM, time(0), tzinfo=UTC)
            if until is None or until >= seal:
                raise SealedWindowError(
                    f"research replay must end before {SEALED_FROM.isoformat()} (the sealed test window)"
                )
        self.store = store
        self.purpose = purpose
        self.since, self.until, self.symbol = since, until, symbol
        self.cursor = ReplayCursor()

    def __iter__(self) -> Iterator[BrokerQuote]:
        for quote in self.store.quotes(symbol=self.symbol, since=self.since, until=self.until):
            self.cursor._advance(quote)
            yield quote
