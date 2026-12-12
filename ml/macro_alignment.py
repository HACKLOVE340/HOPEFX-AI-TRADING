# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""
ml/macro_alignment.py
=====================
Point-in-time alignment of macro series onto bar timestamps.

Why this module exists
----------------------
Every macro join in the feature pipeline used to be

    macro.reindex(bars.index, method="ffill").fillna(0.0)

which has two faults.

1. **It uses a value on the date it is about, not the date it was public.**
   A daily close dated D was attached to every bar stamped from D 00:00, so an
   hourly bar at 01:00 already "knew" a close printed twenty hours later. A
   monthly series stamped on the first day of its reference month (FRED's
   convention: January CPI is dated 2024-01-01 and released mid-February) was
   used about six weeks early, and a quarterly WGC series stamped on the first
   day of its quarter about four months early.
2. **It turns "no data" into a reading.** Bars before a series starts, and bars
   in a gap, received 0.0: a VIX of 0, a yield change of 0, a 0-tonne demand
   change. Those are real-looking values, and the row where the zeros stop is a
   date marker a model can learn.

The rule here
-------------
Each series has a :class:`Publication` rule giving the moment an observation
becomes public, measured from its observation date. An observation is used for
a bar only if it was public at or before the bar's own timestamp. Bars with no
public observation get NaN. The bar timestamp is taken as the decision time; for
bars stamped at their open this is conservative (it waits longer than needed),
never leaky.

Delays are deliberately conservative upper bounds of the usual release
schedule. A US holiday or an unusually late release can still exceed a rule;
that is recorded in each rule's ``basis`` and not modelled.

A frame produced by :func:`align_as_of` is marked (``attrs[AS_OF_MARKER]``) so a
second alignment step does not delay it again.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import cast

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

#: Set on a frame whose rows are already point-in-time on its own index.
AS_OF_MARKER = "hopefx_macro_as_of"


@dataclass(frozen=True)
class Publication:
    """When an observation dated D becomes public.

    ``available_at = normalize(D) + months + business_days + days`` (UTC).
    """

    basis: str
    months: int = 0
    business_days: int = 0
    days: int = 0

    def available_at(self, observed: pd.DatetimeIndex) -> pd.DatetimeIndex:
        out = observed.normalize()
        if self.months:
            out = out + pd.DateOffset(months=self.months)
        if self.business_days:
            out = out + pd.offsets.BDay(self.business_days)
        if self.days:
            out = out + pd.Timedelta(days=self.days)
        return cast(pd.DatetimeIndex, out)


# ── Rules ─────────────────────────────────────────────────────────────────────

MARKET_CLOSE = Publication(
    basis=(
        "daily market close dated D (Yahoo daily bar). US cash and futures sessions close by "
        "22:00 UTC, so the close is used from 00:00 UTC on D+1"
    ),
    days=1,
)
FRED_NEXT_BUSINESS_DAY = Publication(
    basis=(
        "FRED daily series (H.15 yields, TIPS yields, VIXCLS) are posted the business day after "
        "the observation, around 21:15 UTC; used from the start of the second business day after D"
    ),
    business_days=2,
)
FRED_WEEKLY_H10 = Publication(
    basis=(
        "DTWEXBGS (broad dollar, H.10) is released weekly on Monday for the prior week; a Monday "
        "observation is public about seven days and 21 hours later, so used from D+8 days"
    ),
    days=8,
)
MONTHLY_CPI = Publication(
    basis="monthly CPI dated on the first of its reference month, released mid-following month",
    months=1,
    days=20,
)
MONTHLY_LATE = Publication(
    basis="monthly PCE and M2, dated on the first of the month, released near the end of the next month",
    months=2,
)
MONTHLY_FED_FUNDS = Publication(
    basis="FEDFUNDS monthly average, dated on the first of the month, released early the next month",
    months=1,
    days=3,
)
WGC_QUARTERLY = Publication(
    basis=(
        "WGC Gold Demand Trends: the parser stamps Q1 2024 as 2024-01-01; the report follows the "
        "quarter's end by about a month, so used from the quarter start plus 3 months and 45 days"
    ),
    months=3,
    days=45,
)
WGC_MONTHLY = Publication(
    basis="WGC monthly ETF flows, dated on the first of the month, published early the next month",
    months=1,
    days=15,
)
CFTC_COT = Publication(
    basis=(
        "CFTC COT positions as of Tuesday, released Friday about 20:30 UTC; used from D+4 days "
        "(a Friday-stamped value is then delayed further, which is conservative)"
    ),
    days=4,
)

_WGC_RULES: dict[str, Publication] = {
    "wgc_total_demand": WGC_QUARTERLY,
    "wgc_investment": WGC_QUARTERLY,
    "wgc_central_bank": WGC_QUARTERLY,
    "wgc_jewellery": WGC_QUARTERLY,
    "wgc_etf_flow": WGC_MONTHLY,
}

#: Names used by ml.macro_features / ml.advanced_features. Their market series
#: come from Yahoo daily closes (``fetch_macro_history``) or the bundled CSVs,
#: which are the same Yahoo closes.
FEATURE_PUBLICATION: dict[str, Publication] = {
    **dict.fromkeys(
        ("dxy", "vix", "yield_10y", "yield_5y", "gold_etf", "gold", "silver", "spx", "tips", "copper", "oil", "usdcny"),
        MARKET_CLOSE,
    ),
    **_WGC_RULES,
}

#: Names held by ml.macro_store.MacroStore. A store name can be filled from more
#: than one source (``dxy`` is Yahoo DX-Y from the CSV or FRED DTWEXBGS from the
#: bridge), so each rule is the slowest source's.
STORE_PUBLICATION: dict[str, Publication] = {
    "dxy": FRED_WEEKLY_H10,
    "us10y": FRED_NEXT_BUSINESS_DAY,
    "us2y": FRED_NEXT_BUSINESS_DAY,
    "real10y": FRED_NEXT_BUSINESS_DAY,
    "vix": FRED_NEXT_BUSINESS_DAY,
    "cpi": MONTHLY_CPI,
    "cpi_surprise": MONTHLY_CPI,
    "pce": MONTHLY_LATE,
    "m2": MONTHLY_LATE,
    "fed_funds": MONTHLY_FED_FUNDS,
    "gold_etf_flow": MARKET_CLOSE,
    "cot_net_spec": CFTC_COT,
    "cot_net_spec_pct": CFTC_COT,
    "cot_comm_net": CFTC_COT,
    "cot_open_interest": CFTC_COT,
    **_WGC_RULES,
}


# ── Alignment ─────────────────────────────────────────────────────────────────


def _utc_index(index: pd.Index) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(pd.to_datetime(index))
    idx = idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")
    # One resolution for every comparison: pandas 3 keeps the source unit
    # (us, ns, s), and ``asi8`` counts in that unit.
    return idx.as_unit("ns")


def is_as_of(frame: pd.DataFrame | None) -> bool:
    """True when *frame* was produced by :func:`align_as_of` (already point-in-time)."""
    return frame is not None and bool(frame.attrs.get(AS_OF_MARKER))


_warned_unknown: set[str] = set()


def align_as_of(
    macro: pd.DataFrame,
    target_index: pd.Index,
    rules: Mapping[str, Publication],
    *,
    columns: Iterable[str] | None = None,
    max_age: pd.Timedelta | None = None,
) -> pd.DataFrame:
    """Return *macro* as it was known at each timestamp of *target_index*.

    * Each column's observations become usable at ``rules[col].available_at``.
      A column with no rule is returned all-NaN: with no known publication
      delay there is no date at which it is safe to use (fail closed).
    * If *macro* is already point-in-time (:func:`is_as_of`), its own index is
      taken as the availability time and no further delay is added.
    * A bar with no usable observation is NaN. Nothing is zero-filled.
    * *max_age*: a value is dropped (NaN) once the bar is more than *max_age*
      after the moment that value became public.

    The result has *target_index* as its index, the requested columns, and the
    :data:`AS_OF_MARKER` attribute set.
    """
    target_utc = _utc_index(target_index)
    already = is_as_of(macro)
    names = list(columns) if columns is not None else list(macro.columns)
    out: dict[str, np.ndarray] = {}
    macro_idx = _utc_index(macro.index) if len(macro) else pd.DatetimeIndex([], tz="UTC")

    target_ns = target_utc.asi8
    for name in names:
        if name not in macro.columns:
            out[name] = np.full(len(target_utc), np.nan)
            continue
        rule = rules.get(name)
        if rule is None and not already:
            if name not in _warned_unknown:
                logger.warning(
                    "macro alignment: series %r has no publication rule — emitting NaN rather than "
                    "using it on a date it may not have been public",
                    name,
                )
                _warned_unknown.add(name)
            out[name] = np.full(len(target_utc), np.nan)
            continue

        values = pd.to_numeric(pd.Series(macro[name].to_numpy(), index=macro_idx), errors="coerce")
        values = values[np.isfinite(values.to_numpy(dtype=float))]
        if values.empty:
            out[name] = np.full(len(target_utc), np.nan)
            continue
        observed = cast(pd.DatetimeIndex, values.index)
        public = observed if (already or rule is None) else rule.available_at(observed).as_unit("ns")
        # Sort by publication time, then observation time, so that of several
        # values public at the same instant the newest observation wins.
        order = np.lexsort((observed.asi8, public.asi8))
        public_ns = public.asi8[order]
        vals = values.to_numpy(dtype=float)[order]

        pos = np.searchsorted(public_ns, target_ns, side="right") - 1
        result = np.full(len(target_utc), np.nan)
        have = pos >= 0
        result[have] = vals[pos[have]]
        if max_age is not None:
            age = np.full(len(target_utc), np.iinfo(np.int64).max, dtype=np.int64)
            age[have] = target_ns[have] - public_ns[pos[have]]
            result[age > pd.Timedelta(max_age).value] = np.nan
        out[name] = result

    frame = pd.DataFrame(out, index=target_index, columns=names, dtype=float)
    frame.attrs[AS_OF_MARKER] = True
    return frame
