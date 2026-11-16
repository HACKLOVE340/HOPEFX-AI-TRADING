"""Derive genuine microstructure features from real XAUUSD tick data.

``ml/advanced_features.add_microstructure_features`` computes *proxies*: the
high-low range stands in for the spread, and bar volume stands in for order
flow. That is all a bar series can support. Real ticks support the measured
quantities, and they are not the same thing — a bar's high-low range is the
day's excursion, not the cost of crossing the book.

This module turns raw ticks into one row per calendar day, with:

    ``spread_bps``      median quoted spread in basis points
    ``spread_p90_bps``  90th-percentile spread — the expensive tail
    ``tick_imbalance``  (ask-volume − bid-volume) / total volume
    ``tick_count``      observations that day
    ``ticks_per_min``   arrival intensity
    ``up_tick_ratio``   share of ticks where the mid rose
    ``microprice_bias`` size-weighted mid vs plain mid, in bps
    ``realised_vol_bps`` realised volatility over tick returns

Everything is measured, nothing is modelled. A day with too few ticks is
dropped rather than filled, because a spread estimated from 40 observations is
not a measurement of anything an execution would see.

Usage
-----
    python ml/tick_features.py data/real/ticks/*.csv.gz -o data/real/xauusd_tick_features.csv
"""

from __future__ import annotations

import argparse
import glob
import gzip
import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

#: Below this many ticks a day, the spread statistics are noise.
MIN_TICKS_PER_DAY = 500


def _read_one(path: str) -> pd.DataFrame:
    """Read one compressed weekly tick file into a typed frame."""
    df = pd.read_csv(path, compression="gzip")
    df.columns = [str(c).strip().lower() for c in df.columns]

    required = {"timestamp", "ask", "bid"}
    if not required.issubset(df.columns):
        raise ValueError(f"{path}: expected {sorted(required)}, found {list(df.columns)}")

    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, format="mixed")
    for col in ("ask", "bid", "ask_volume", "bid_volume"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # A crossed or zero quote is not a price. Dropping is honest; averaging the
    # two sides would invent a spread that was never quoted.
    bad = (df["ask"] <= 0) | (df["bid"] <= 0) | (df["ask"] < df["bid"])
    if int(bad.sum()):
        logger.warning("%s: dropped %d crossed/non-positive quotes", path, int(bad.sum()))
        df = df[~bad]

    return df.dropna(subset=["timestamp", "ask", "bid"])


def _aggregate_day(group: pd.DataFrame) -> pd.Series | None:
    """Reduce one day's ticks to the measured microstructure summary."""
    n = len(group)
    if n < MIN_TICKS_PER_DAY:
        return None

    mid = (group["ask"].to_numpy() + group["bid"].to_numpy()) / 2.0
    spread = group["ask"].to_numpy() - group["bid"].to_numpy()
    spread_bps = spread / mid * 1e4

    tick_ret = np.diff(mid) / mid[:-1]
    up_ratio = float((tick_ret > 0).mean()) if len(tick_ret) else np.nan  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison

    volumes_present = "ask_volume" in group.columns and "bid_volume" in group.columns
    if volumes_present:
        av = float(group["ask_volume"].sum())  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
        bv = float(group["bid_volume"].sum())  # noqa: nan-ok — bool-mask count, NaN cannot survive a comparison
        imbalance = (av - bv) / (av + bv) if (av + bv) > 0 else np.nan

        # Microprice: the volume-weighted mid. It leans towards the side with
        # less size resting, which is the side price is more likely to move to.
        a_vol = group["ask_volume"].to_numpy(dtype=float)
        b_vol = group["bid_volume"].to_numpy(dtype=float)
        total = a_vol + b_vol
        with np.errstate(invalid="ignore", divide="ignore"):
            micro = (group["bid"].to_numpy() * a_vol + group["ask"].to_numpy() * b_vol) / total
        bias = np.nanmean((micro - mid) / mid * 1e4)
    else:
        imbalance = np.nan
        bias = np.nan

    span = (group["timestamp"].iloc[-1] - group["timestamp"].iloc[0]).total_seconds()
    minutes = max(span / 60.0, 1.0)

    return pd.Series(
        {
            "date": group["timestamp"].iloc[0].normalize(),
            "tick_count": n,
            "ticks_per_min": n / minutes,
            "spread_bps": float(np.median(spread_bps)),
            "spread_p90_bps": float(np.percentile(spread_bps, 90)),
            "tick_imbalance": imbalance,
            "up_tick_ratio": up_ratio,
            "microprice_bias": bias,
            "realised_vol_bps": float(np.std(tick_ret) * 1e4) if len(tick_ret) else np.nan,
        }
    )


def build(tick_paths: list[str]) -> pd.DataFrame:
    """Aggregate every tick file to daily microstructure rows."""
    rows: list[pd.Series] = []
    total_ticks = 0

    for path in sorted(tick_paths):
        df = _read_one(path)
        total_ticks += len(df)
        logger.info("%s: %d ticks", Path(path).name, len(df))
        for _, group in df.groupby(df["timestamp"].dt.date):
            row = _aggregate_day(group)
            if row is not None:
                rows.append(row)

    if not rows:
        raise ValueError(
            "no day produced a microstructure row. Every day had fewer than "
            f"{MIN_TICKS_PER_DAY} ticks after cleaning — check the input files "
            "rather than lowering the threshold."
        )

    out = pd.DataFrame(rows).set_index("date").sort_index()
    logger.info(
        "Built %d daily microstructure rows from %d ticks across %d files",
        len(out),
        total_ticks,
        len(tick_paths),
    )
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tick_files", nargs="+", help="Compressed tick CSVs (glob OK)")
    parser.add_argument("-o", "--out", default="data/real/xauusd_tick_features.csv")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    paths: list[str] = []
    for pattern in args.tick_files:
        matched = glob.glob(pattern)
        paths.extend(matched or [pattern])

    frame = build(paths)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out_path, index=True)

    provenance = {
        "source": "Touhid-HZ/xauusd-tick-data-2026 (Dukascopy), MIT",
        "files_used": [Path(p).name for p in sorted(paths)],
        "tick_rows": int(sum(len(_read_one(p)) for p in sorted(paths))),
        "days": int(len(frame)),
        "min_ticks_per_day": MIN_TICKS_PER_DAY,
        "columns": list(frame.columns),
        "note": (
            "Measured from quoted ticks, not a proxy from bars. Days below "
            "MIN_TICKS_PER_DAY are absent, not filled."
        ),
    }
    prov_path = out_path.with_suffix(".provenance.json")
    with prov_path.open("w", encoding="utf-8") as f:
        json.dump(provenance, f, indent=2)

    print(frame.describe().to_string())
    print(f"\nwrote {out_path} and {prov_path}")


if __name__ == "__main__":
    main()
