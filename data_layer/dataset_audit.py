# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Dataset audit: is this OHLCV file fit to train or measure on?

Why this lives in `data_layer` and not in `scripts/`
----------------------------------------------------
It was written as `scripts/audit_market_dataset.py`, and everything that needs to
call it is either a script or `ml`. `package_register.toml` forbids `ml ->
scripts`, and widening that edge to let one hard-coded path through would trade a
reviewed architectural boundary for a convenience. `data_layer` is the correct
owner on every axis the register cares about:

* `ml -> data_layer` and `scripts -> data_layer` are both already allowed, so no
  new edge is introduced for either caller;
* the flat-bar tolerance it binds to (`SYNTHETIC_MEAN_TOLERANCE`) is defined in
  `data_layer.orchestrator`, so moving here removes a cross-package import
  rather than adding one;
* auditing whether an OHLCV artifact is fit to train on is a data-layer
  question, and the live-feed equivalents already live beside it.

It briefly lived in `market_data`, which the register showed was wrong:
`market_data` is a leaf permitted only `redis` and `utils`, so it could not
reach the tolerance constant and the gate refused the edge. That refusal is the
gate doing its job.

`scripts/audit_market_dataset.py` re-exports all of this and keeps its CLI, so
every documented invocation still works.

What is measured, and why
-------------------------
* **provenance** — rows, duplicates, monotonicity. A duplicated timestamp
  silently weights one bar twice in every rolling feature.
* **OHLC integrity** — high >= max(open, close), low <= min(open, close). A bar
  that violates this makes the entire candle geometry meaningless for anyone
  reading a range break, and it is the signature of a bad aggregate.
* **calendar** — weekend bars, gap distribution. Gold does not trade at weekends;
  a weekend bar is either a different instrument, a bad timestamp, or a fill.
* **flat bars** — a bar where open == high == low == close. Not necessarily
  synthetic: it can be a genuine no-trade day, a holiday, or a feed artefact.
* **returns** — distribution sanity, autocorrelation. Autocorrelation of
  *returns* at the prediction horizon is a leakage signature.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# Bind the tolerance to the repository's own detector rather than re-deciding it
# here. If `detect_synthetic_bars` is recalibrated, this audit must move with it
# or the two will silently disagree about the same file.
#
# Imported from `data_layer.validation`, where it is DEFINED, not from
# `data_layer.orchestrator`, which merely re-exports it. Going through the
# orchestrator created a real import cycle — orchestrator re-exports this module
# so that callers outside `data_layer` can reach it through the public surface,
# and this module imported the orchestrator to get the tolerance back. The gate
# caught it (gate_j_circular_imports). Importing the definition rather than the
# re-export removes the edge entirely.
from data_layer.validation import SYNTHETIC_MEAN_TOLERANCE

__all__ = ["Check", "DatasetAudit", "audit", "blocking_summary"]


@dataclass
class Check:
    """One measurement and what it means."""

    name: str
    ok: bool
    detail: str
    blocking: bool = True


@dataclass
class DatasetAudit:
    path: str
    rows: int = 0
    first: str = ""
    last: str = ""
    columns: list[str] = field(default_factory=list)
    sha256: str = ""
    checks: list[Check] = field(default_factory=list)

    @property
    def blocking_failures(self) -> list[Check]:
        return [c for c in self.checks if c.blocking and not c.ok]

    @property
    def warnings(self) -> list[Check]:
        return [c for c in self.checks if not c.blocking and not c.ok]

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["checks"] = [asdict(c) for c in self.checks]
        out["blocking_failure_count"] = len(self.blocking_failures)
        out["warning_count"] = len(self.warnings)
        return out


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def audit(path: Path, *, max_flat_share: float = 0.05, max_zero_volume_share: float = 0.25) -> DatasetAudit:
    """Audit *path* and return every measurement it is worth making."""
    out = DatasetAudit(path=str(path), sha256=_sha256(path))
    df = pd.read_csv(path, parse_dates=["Date"]).set_index("Date").sort_index()

    out.rows = len(df)
    out.first = str(df.index.min())
    out.last = str(df.index.max())
    out.columns = [c for c in df.columns]

    # ---- provenance ------------------------------------------------------
    out.checks.append(
        Check(
            "timestamps_are_unique",
            ok=not df.index.duplicated().any(),
            detail=f"{int(df.index.duplicated().sum())} duplicated timestamp(s)",
        )
    )
    out.checks.append(
        Check("timestamps_are_ordered", ok=bool(df.index.is_monotonic_increasing), detail="monotonic after sort")
    )
    out.checks.append(
        Check(
            "no_missing_ohlc",
            ok=not df[["open", "high", "low", "close"]].isna().any().any(),
            detail=f"{int(df[['open', 'high', 'low', 'close']].isna().any(axis=1).sum())} row(s) with a missing price",
        )
    )
    out.checks.append(
        Check(
            "prices_are_positive",
            ok=not (df[["open", "high", "low", "close"]] <= 0).any().any(),
            detail=f"{int((df[['open', 'high', 'low', 'close']] <= 0).any(axis=1).sum())} row(s) with a non-positive price",
        )
    )

    # ---- OHLC integrity --------------------------------------------------
    hi_bad = int((df["high"] < df[["open", "close"]].max(axis=1)).sum())
    lo_bad = int((df["low"] > df[["open", "close"]].min(axis=1)).sum())
    total_bad = hi_bad + lo_bad
    # Blocking, not advisory: a bar whose high is below its own close cannot be
    # used for any range, breakout or ATR feature without corrupting it.
    out.checks.append(
        Check(
            "ohlc_is_internally_consistent",
            ok=total_bad == 0,
            detail=(
                f"{hi_bad} bar(s) with high < max(open, close); "
                f"{lo_bad} bar(s) with low > min(open, close); "
                f"{total_bad} of {len(df)} ({total_bad / max(len(df), 1):.2%})"
            ),
        )
    )

    # ---- calendar --------------------------------------------------------
    dow = df.index.day_of_week
    weekend = int((dow >= 5).sum())
    out.checks.append(
        Check(
            "no_weekend_bars",
            ok=weekend == 0,
            detail=f"{weekend} bar(s) on Saturday/Sunday ({weekend / max(len(df), 1):.2%})",
        )
    )
    gap_days = df.index.to_series().diff().dt.days
    out.checks.append(
        Check(
            "no_large_calendar_gaps",
            ok=int((gap_days > 10).sum()) == 0,
            detail=f"{int((gap_days > 10).sum())} gap(s) longer than 10 days; max {gap_days.max()} days",
        )
    )

    # ---- flat bars -------------------------------------------------------
    flat = df[["open", "high", "low", "close"]].nunique(axis=1) == 1
    flat_n = int(flat.sum())
    share = flat_n / max(len(df), 1)
    # The registry claims flat bars are priced at the month mean close. Test that
    # claim at the tolerance the repository's own detector uses, not exact
    # equality: `detect_synthetic_bars` runs at SYNTHETIC_MEAN_TOLERANCE = 0.002,
    # so a bar 0.1% off the month mean still counts as priced there. An earlier
    # version of this check demanded exact equality and therefore reported 0 of
    # 812 -- measuring a stricter hypothesis than the claim, and "disproving"
    # something that was substantially true. The tolerance is imported, never
    # re-typed, so the audit and the gate cannot drift apart.
    month_mean = df.groupby([df.index.year, df.index.month])["close"].transform("mean")
    within_tol = (df["close"] - month_mean).abs() <= SYNTHETIC_MEAN_TOLERANCE * month_mean
    at_mean = int((flat & within_tol).sum())  # healer: ignore -- count of a bool & bool mask; cannot be NaN
    flat_share_at_mean = at_mean / max(len(df), 1)
    out.checks.append(
        Check(
            "flat_bars_are_rare",
            ok=share <= max_flat_share,
            detail=(
                f"{flat_n} bar(s) with open==high==low==close ({share:.2%}); "
                f"limit {max_flat_share:.0%}. "
                f"{at_mean} of them ({flat_share_at_mean:.2%} of all "
                f"bars) sit within {SYNTHETIC_MEAN_TOLERANCE:.1%} of their own month "
                "mean close -- the manufactured gap-fill signature. A high value here "
                "supports the registry caveat; a value near zero would not"
            ),
            blocking=False,  # a genuine no-trade day is real data; flagged, not fatal
        )
    )

    # ---- volume ----------------------------------------------------------
    zero_vol = int((df["volume"] == 0).sum())
    out.checks.append(
        Check(
            "volume_is_mostly_populated",
            ok=(zero_vol / max(len(df), 1)) <= max_zero_volume_share,
            detail=f"{zero_vol} bar(s) with zero volume ({zero_vol / max(len(df), 1):.2%})",
            blocking=False,
        )
    )

    # ---- returns ---------------------------------------------------------
    ret = np.log(df["close"]).diff().dropna()
    out.checks.append(
        Check(
            "returns_are_finite",
            ok=bool(np.isfinite(ret).all()),
            detail=f"{int((~np.isfinite(ret)).sum())} non-finite log return(s)",
        )
    )
    # |autocorr| at the prediction horizon is the leakage signature. A return that
    # predicts itself is either overlapping windows or a shifted target.
    ac1 = float(ret.autocorr(1)) if len(ret) > 2 else 0.0
    out.checks.append(
        Check(
            "no_return_autocorrelation_at_lag_1",
            ok=abs(ac1) < 0.15,
            detail=f"lag-1 autocorrelation {ac1:+.4f} (|x| < 0.15 expected for a tradable series)",
            blocking=False,
        )
    )
    out.checks.append(
        Check(
            "return_dispersion_is_plausible",
            ok=0.001 < float(ret.std()) < 0.10,
            detail=f"daily log-return std {ret.std():.6f} (0.001..0.10 expected for gold)",
            blocking=False,
        )
    )

    return out


def blocking_summary(result: DatasetAudit) -> str:
    """One line naming every blocking failure, for a refusal message."""
    return "; ".join(f"{c.name} ({c.detail})" for c in result.blocking_failures)
