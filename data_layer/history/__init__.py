# HOPEFX-AI-TRADING
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Broker price history, kept in our own store.

* :mod:`.store` — append-only SQLite store; each bar names its broker; survives
  the broker being disconnected or removed.
* :mod:`.sources` — read-only adapters (OANDA, ccxt exchanges, MT5, IBKR).
* :mod:`.backfill` — resumable backfill back to the broker's first bar, forward
  to now, and gap repair. Off unless ``BAR_BACKFILL_ENABLED=true``.
* :mod:`.consolidate` — one longer series across brokers, raw bars untouched.

Docs: ``docs/ai/data-plant/BROKER_HISTORY.md``.
"""

from .backfill import Backfiller, BackfillDisabled, SeriesReport
from .consolidate import Consolidated, consolidate
from .gaps import Gap, find_gaps
from .model import ALL_TIMEFRAMES, Bar, Timeframe, make_bar
from .sources import CcxtHistory, HistorySource, IbkrHistory, Mt5History, OandaHistory, SourceError
from .store import HistoryStore

__all__ = [
    "ALL_TIMEFRAMES",
    "Backfiller",
    "BackfillDisabled",
    "Bar",
    "CcxtHistory",
    "Consolidated",
    "Gap",
    "HistorySource",
    "HistoryStore",
    "IbkrHistory",
    "Mt5History",
    "OandaHistory",
    "SeriesReport",
    "SourceError",
    "Timeframe",
    "consolidate",
    "find_gaps",
    "make_bar",
]
