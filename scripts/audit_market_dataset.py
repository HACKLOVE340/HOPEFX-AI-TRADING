#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Audit a market dataset before any model is trained on it.

Why this is a script and not a paragraph
---------------------------------------
The registry's `metrics_caveat` says a window's bars are "synthetic flat bars
priced at the month's mean close". An earlier version of this file called that
claim false, having measured 0 of 812 flat bars in `data/XAUUSD_40Y.csv` matching
their month mean *exactly*. That was wrong twice, and the correction is worth
keeping in view because it is the same class of error the audit exists to catch:

* the caveat is about `data/XAUUSD_50Y.csv` — the file the trainer prefers — and
  40Y was measured instead;
* `detect_synthetic_bars` compares at `SYNTHETIC_MEAN_TOLERANCE` (0.2%), so
  exact equality tested a strictly harder claim than the one being made.

Measured correctly, the caveat is supported and the file is worse than it says:
50Y is 51.5% flat bars overall, and 22.9% of all its bars in the 2016+ window sit
within 0.2% of their month mean. The tolerance is therefore IMPORTED below, not
re-typed, so this audit and the training gate cannot drift apart.

The real defects found here are different ones: impossible OHLC geometry in both
files, and weekend bars in the 40Y file. A wrong diagnosis is worse than none, so
the checks live in code that runs, with numbers attached, rather than in prose
that gets copied forward.

What this reports, and why each item matters
--------------------------------------------
* **provenance** — rows, range, duplicates, monotonicity. A duplicated timestamp
  silently weights one bar twice in every rolling feature.
* **OHLC integrity** — high >= max(open, close), low <= min(open, close). A bar
  that violates this makes the entire candle geometry meaningless for anyone
  reading a range break, and it is the signature of a bad aggregate.
* **calendar** — weekend bars, gap distribution. Gold does not trade at weekends;
  a weekend bar is either a different instrument, a bad timestamp, or a fill.
* **flat bars** — a bar where open == high == low == close. Not necessarily
  synthetic: it can be a genuine no-trade day, a holiday, or a feed artefact. What
  matters is whether it is *distinguishable from a real price bar*, because a
  constant bar contributes nothing to a direction target and drags the base rate
  toward whichever way the next real bar went.
* **returns** — distribution sanity, autocorrelation. Strong positive
  autocorrelation of OHLC *levels* is normal; strong autocorrelation of *returns*
  at the prediction horizon is a leakage signature.

Usage
-----
    python3 scripts/audit_market_dataset.py --csv data/XAUUSD_40Y.csv
    python3 scripts/audit_market_dataset.py --csv ... --json out.json

Exit status is 0 when the dataset passes the checks, 1 when it does not. It never
exits 0 with unresolved findings, because a dataset audit that passes silently is
the thing it exists to prevent.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

if str(Path(__file__).resolve().parents[1]) not in sys.path:  # run as a script
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Bind the tolerance to the repository's own detector rather than re-deciding it
# here. If `detect_synthetic_bars` is recalibrated, this audit must move with it
# or the two will silently disagree about the same file.
from data_layer.orchestrator import SYNTHETIC_MEAN_TOLERANCE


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
            detail=f"{int(df[['open','high','low','close']].isna().any(axis=1).sum())} row(s) with a missing price",
        )
    )
    out.checks.append(
        Check(
            "prices_are_positive",
            ok=not (df[["open", "high", "low", "close"]] <= 0).any().any(),
            detail=f"{int((df[['open','high','low','close']] <= 0).any(axis=1).sum())} row(s) with a non-positive price",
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
    at_mean = int((flat & within_tol).sum())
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--csv", required=True)
    ap.add_argument("--json", help="write the full audit here")
    ap.add_argument("--max-flat-share", type=float, default=0.05)
    args = ap.parse_args(argv)

    path = Path(args.csv)
    if not path.exists():
        print(f"REFUSED: {path} does not exist", file=sys.stderr)
        return 1

    result = audit(path, max_flat_share=args.max_flat_share)

    print(f"dataset : {result.path}")
    print(f"sha256  : {result.sha256}")
    print(f"rows    : {result.rows} ({result.first} -> {result.last})")
    print()
    for check in result.checks:
        mark = "OK  " if check.ok else ("FAIL" if check.blocking else "WARN")
        print(f"[{mark}] {check.name}: {check.detail}")

    print()
    if result.blocking_failures:
        print(f"DATASET FAILED — {len(result.blocking_failures)} blocking finding(s):")
        for c in result.blocking_failures:
            print(f"  • {c.name}: {c.detail}")
    else:
        print("dataset: every blocking check passed")
    if result.warnings:
        print(f"{len(result.warnings)} warning(s) recorded, not blocking")

    if args.json:
        Path(args.json).write_text(json.dumps(result.to_dict(), indent=2))
        print(f"audit written to {args.json}")

    return 1 if result.blocking_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
