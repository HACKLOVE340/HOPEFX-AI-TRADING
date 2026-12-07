"""Dukascopy price data is local-only (owner decision 2026-11-30).

Tests that need the local copy skip with this reason when it is absent; the
absent state itself is tested by test_dukascopy_data_is_not_committed.py.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_OHLCV = Path(__file__).resolve().parents[2] / "data" / "approved_sources" / "ohlcv"
_SYMBOLS = ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD")

DUKASCOPY_LOCAL_PRESENT = all(
    (_OHLCV / f"{s}_D1.csv.gz").exists() and (_OHLCV / f"{s}_H1.csv.gz").exists() for s in _SYMBOLS
)

requires_local_dukascopy = pytest.mark.skipif(
    not DUKASCOPY_LOCAL_PRESENT,
    reason=(
        "Dukascopy exports are not in git (personal, non-commercial licence); "
        "regenerate locally with `python scripts/fetch_approved_market_exports.py`"
    ),
)
