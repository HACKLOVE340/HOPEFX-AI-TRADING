# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Compatibility adapter: Yahoo does not supply this platform's spot XAUUSD.

GC=F is a COMEX futures contract and GLD is an ETF, not spot gold. Neither
may enter the spot consensus. Keep this adapter visible in diagnostics so an
unsupported instrument is distinguishable from an upstream outage.
"""

from __future__ import annotations

from typing import Any

from data_layer.feeds.gold.base import GoldFeedBase
from data_layer.types import FeedSource, GoldTick


class YahooGoldFeed(GoldFeedBase):
    name = FeedSource.YAHOO

    @property
    def is_configured(self) -> bool:
        return False

    async def fetch_tick(self) -> GoldTick:
        raise RuntimeError("Yahoo has no configured spot XAUUSD source; GC=F/GLD are not spot")

    def health_summary(self) -> dict[str, Any]:
        return {
            **super().health_summary(),
            "status": "unsupported_instrument",
            "reason": "Yahoo futures/ETF prices must not be labelled spot XAUUSD",
        }
