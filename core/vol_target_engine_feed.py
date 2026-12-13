# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Feeds the shared engine's portfolio vol target (ADR 0072) its daily bars and its book.

``RiskManager.size_order`` is synchronous and must not wait on the network, so
the daily bars come from a cache that a background task refreshes through the
same source the order route uses (``api.trading._vol_target_daily_bars``: the
approved daily export, else the symbol's configured yfinance ticker). A symbol
the cache has not fetched yet answers ``None``, which the layer refuses as
``insufficient_history``; it is then fetched on the next refresh.

XAUUSD has no fresh daily source by design (no yfinance ticker; the export is
frozen), so gold keeps refusing ``vol_target:stale:XAUUSD`` until a licensed
daily feed exists. Nothing here adds a source.

The book is read from the shared paper broker at the moment of sizing (never
cached). A broker that is not the paper broker, or one that cannot be read,
refuses ``vol_target:book_unmeasured``.

The refresher fetches nothing while ``VOL_TARGET_PAPER_ENABLED`` is off.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from risk import vol_target as vt

logger = logging.getLogger(__name__)

REFRESH_S = 600.0
# Bars fetched longer ago than this are not served; the layer then refuses.
MAX_CACHE_AGE_S = 3 * 3600.0


class DailyBarCache:
    def __init__(self, fetch: Callable[[str], Awaitable[Any]], symbols: Iterable[str] = ()) -> None:
        self._fetch = fetch
        self._bars: dict[str, tuple[float, list[Any]]] = {}
        self._watch: set[str] = {vt._norm_symbol(s) for s in symbols if s}

    def provider(self, symbol: str) -> list[Any] | None:
        sym = vt._norm_symbol(symbol)
        self._watch.add(sym)
        hit = self._bars.get(sym)
        if hit is None or time.monotonic() - hit[0] > MAX_CACHE_AGE_S:
            return None
        return hit[1]

    @property
    def watched(self) -> set[str]:
        return set(self._watch)

    async def refresh_once(self) -> dict[str, str]:
        """Fetch every watched symbol. ``{symbol: "ok" | "empty" | "error:<Type>"}``."""
        out: dict[str, str] = {}
        for sym in sorted(self._watch):
            try:
                bars = await self._fetch(sym)
            except Exception as exc:  # a failed fetch leaves the old entry to age out
                logger.warning("vol_target engine feed: %s daily bars failed: %s", sym, type(exc).__name__)
                out[sym] = f"error:{type(exc).__name__}"
                continue
            if bars:
                self._bars[sym] = (time.monotonic(), list(bars))
                out[sym] = "ok"
            else:
                out[sym] = "empty"
        return out

    async def loop(self) -> None:
        while True:
            if vt.enabled():
                await self.refresh_once()
            await asyncio.sleep(REFRESH_S)


def shared_book_provider(get_broker: Callable[[], Any]) -> Callable[[], list[vt.BookPosition]]:
    """Read the shared paper broker's open positions synchronously, at sizing time."""

    def provider() -> list[vt.BookPosition]:
        from brokers.paper_trading import PaperTradingBroker
        from core.side import UnknownSideError, normalise_side

        broker = get_broker()
        if not isinstance(broker, PaperTradingBroker):
            raise vt.VolTargetRefusal("book_unmeasured")
        try:
            shared = broker._redis_state is not None or broker._api_workers() > 1
            if shared and not getattr(broker._consistency_depth, "value", 0):
                rows = broker.invoke_consistent("_get_positions_sync")
            else:
                rows = broker._get_positions_sync()
        except Exception as exc:
            raise vt.VolTargetRefusal("book_unmeasured") from exc
        book = []
        for p in rows or []:
            side = getattr(p, "side", None)
            try:
                sign = 1 if normalise_side(getattr(side, "value", side)) == "BUY" else -1
            except UnknownSideError as exc:
                raise vt.VolTargetRefusal("book_unmeasured") from exc
            book.append(
                vt.BookPosition(
                    str(p.symbol),
                    sign * abs(float(p.quantity or 0)),
                    float(getattr(p, "current_price", 0) or 0),
                )
            )
        return book

    return provider


def wire(s: Any) -> DailyBarCache | None:
    """Give ``s.risk_manager`` its vol-target sources and start the refresher."""
    rm = getattr(s, "risk_manager", None)
    if rm is None or not hasattr(rm, "set_vol_target_providers"):
        return None
    from api.auth import ALLOWED_SYMBOLS
    from api.trading import _vol_target_daily_bars

    cache = DailyBarCache(_vol_target_daily_bars, ALLOWED_SYMBOLS)
    rm.set_vol_target_providers(bars=cache.provider, book=shared_book_provider(lambda: getattr(s, "broker", None)))
    task = asyncio.create_task(cache.loop())
    tasks = getattr(s, "background_tasks", None)
    if isinstance(tasks, list):
        tasks.append(task)
    s.vol_target_bar_cache = cache
    logger.info(
        "vol_target engine feed wired (%d symbols watched; fetches only while the flag is on)", len(cache.watched)
    )
    return cache
