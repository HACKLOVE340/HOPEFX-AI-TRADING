# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""
data_layer/feeds/macro/fred.py
================================
FRED (Federal Reserve Economic Data) adapter.

Fetches the macro series that most directly drive gold prices:
  - DXY proxy (DTWEXBGS)   — Trade-weighted USD index
  - US 10Y yield (DGS10)   — Real yield proxy
  - US 2Y yield  (DGS2)    — Short-end rate
  - CPI (CPIAUCNS)         — Inflation
  - PCE (PCEPI)            — Fed's preferred inflation gauge
  - VIX (VIXCLS)           — Risk-off proxy
  - Real 10Y yield (DFII10)— TIPS yield (most direct gold driver)
  - Fed Funds Rate (FEDFUNDS)
  - M2 Money Supply (M2SL) — Monetary expansion proxy

FRED_API_KEY is required. Without it ``fetch_series`` returns an empty Series
without sending a request, so nothing is retrieved and MacroStoreBridge falls
back to the bundled CSVs in data/macro/ — which go stale.

This docstring previously read "Free tier: 120 req/day without key, 500 req/day
with free key", contradicting the comment in ``fetch_series`` a hundred lines
below it and implying a keyless deployment would still get data. It gets none.

Get a free key at: https://fred.stlouisfed.org/docs/api/api_key.html
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

UTC = timezone.utc

import aiohttp
import pandas as pd

logger = logging.getLogger(__name__)

_FRED_BASE = "https://api.stlouisfed.org/fred/series/observations"

# Do NOT read FRED_API_KEY at module level — .env may not be loaded yet at
# import time. The key is read inside fetch_series() on every call so it
# picks up the value after python-dotenv has populated the environment.
_FRED_KEY = ""  # kept for backward-compat imports; not used internally

# Series definitions: (series_id, human_name, gold_impact_direction)
# gold_impact_direction: +1 = rising value is bullish for gold, -1 = bearish
FRED_SERIES: dict[str, tuple[str, int]] = {
    "dxy": ("DTWEXBGS", -1),  # strong dollar → bearish gold
    "us10y": ("DGS10", -1),  # rising yields → bearish gold
    "us2y": ("DGS2", -1),
    "real10y": ("DFII10", -1),  # TIPS yield — strongest gold driver
    "cpi": ("CPIAUCNS", +1),  # inflation → bullish gold
    "pce": ("PCEPI", +1),
    "vix": ("VIXCLS", +1),  # fear → bullish gold
    "fed_funds": ("FEDFUNDS", -1),
    "m2": ("M2SL", +1),  # money supply → bullish gold
}

_HTTP_TIMEOUT = aiohttp.ClientTimeout(total=15.0)


class FREDFeed:
    """
    Async FRED data fetcher.

    Fetches the last N observations for each series and returns
    a dict of {series_name: pd.Series(float, DatetimeIndex)}.
    """

    def __init__(self) -> None:
        self._session: aiohttp.ClientSession | None = None
        # Suppress repeated "unreachable" warnings — log once per series per
        # provider lifetime so the log is not flooded when FRED is offline.
        self._warned_series: set[str] = set()
        # One-shot guard for the missing-API-key warning: there are many series
        # and a daily refresh loop, so this must not become a log flood.
        self._key_warned: bool = False

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=_HTTP_TIMEOUT)
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    def is_configured(self) -> bool:
        """True when FRED_API_KEY is set.

        Checked at call time, matching ``fetch_series`` — ``.env`` may not be
        loaded yet at import time, so this must not cache the answer.

        A missing key is not a transient condition: it cannot succeed on
        retry, only on an operator setting the variable. Callers (notably
        ``MacroStoreBridge.start()``) use this to skip retrying a fetch that
        is already known, before making any request, to be unsucceedable —
        as opposed to a network error or a 5xx, which genuinely may clear on
        the next attempt and should still be retried.
        """
        return bool(os.getenv("FRED_API_KEY", ""))

    async def fetch_series(
        self,
        series_id: str,
        observation_start: str | None = None,
        limit: int = 500,
    ) -> pd.Series:
        """
        Fetch a single FRED series.

        Returns pd.Series(float, DatetimeIndex[UTC]).
        Returns empty Series on error.
        """
        if not observation_start:
            start = (datetime.now(UTC) - timedelta(days=365 * 5)).strftime("%Y-%m-%d")
        else:
            start = observation_start

        # Read the API key at call time so it is picked up after .env is loaded.
        # FRED requires an API key for all requests since 2024; without one
        # every request returns HTTP 400.
        fred_key = os.getenv("FRED_API_KEY", "")
        if not fred_key:
            # Say this once, at WARNING. At DEBUG it was invisible in
            # production, and it is the root cause of every downstream macro
            # symptom: no key means every series comes back empty, which means
            # the bridge falls through to the bundled CSVs and serves months-old
            # observations. One warning, not one per series per refresh cycle.
            if not self._key_warned:
                logger.warning(
                    "FRED_API_KEY is not set — no macro series can be fetched. Macro features will "
                    "fall back to the bundled CSVs in data/macro/, which may be months old. "
                    "Get a free key at https://fred.stlouisfed.org/docs/api/api_key.html"
                )
                self._key_warned = True
            return pd.Series(dtype=float)

        params: dict[str, str | int] = {
            "series_id": series_id,
            "observation_start": start,
            "file_type": "json",
            "sort_order": "asc",
            "limit": limit,
            "api_key": fred_key,
        }

        try:
            session = await self._get_session()
            async with session.get(_FRED_BASE, params=params) as resp:
                resp.raise_for_status()
                data = await resp.json()

            observations = data.get("observations", [])
            records = []
            for obs in observations:
                val = obs.get("value", ".")
                if val == ".":
                    continue
                try:
                    records.append(
                        (
                            pd.Timestamp(obs["date"], tz="UTC"),
                            float(val),
                        )
                    )
                except (ValueError, KeyError):
                    continue

            if not records:
                return pd.Series(dtype=float)

            idx, vals = zip(*records, strict=False)
            return pd.Series(vals, index=pd.DatetimeIndex(idx), dtype=float)

        except Exception as exc:
            # Log first failure per series as INFO; suppress repeats to DEBUG.
            # FRED being unreachable is expected in offline/dev environments —
            # the MacroStoreBridge injects neutral series as a fallback.
            if series_id not in self._warned_series:
                logger.info("FRED fetch_series %s error: %s", series_id, exc)
                self._warned_series.add(series_id)
            else:
                logger.debug("FRED fetch_series %s error (suppressed): %s", series_id, exc)
            return pd.Series(dtype=float)

    async def fetch_all(self, observation_start: str | None = None) -> dict[str, pd.Series]:
        """
        Fetch all configured FRED series concurrently.

        Returns {series_name: pd.Series}.
        """
        tasks = {
            name: asyncio.create_task(self.fetch_series(series_id, observation_start))
            for name, (series_id, _) in FRED_SERIES.items()
        }
        results: dict[str, pd.Series] = {}
        for name, task in tasks.items():
            try:
                results[name] = await task
                logger.debug("FRED %s: %d observations", name, len(results[name]))
            except Exception as exc:
                logger.debug("FRED %s failed: %s", name, exc)
                results[name] = pd.Series(dtype=float)

        return results

    async def fetch_latest_values(self) -> dict[str, float | None]:
        """
        Return the most recent value for each series.

        Used for real-time macro snapshot injection.
        """
        all_series = await self.fetch_all(
            observation_start=(datetime.now(UTC) - timedelta(days=30)).strftime("%Y-%m-%d")
        )
        return {name: float(series.iloc[-1]) if not series.empty else None for name, series in all_series.items()}


# Module-level singleton
fred_feed = FREDFeed()
