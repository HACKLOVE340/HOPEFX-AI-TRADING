"""Forward feature builder for the frozen C1 spec: reads ONLY data dated on/after FORWARD_START.

Owner decision 2026-11-30 (relayed): bars from 2026-12-01 onwards are forward data; 2024-07-10 to
2026-11-30 stays protected. Every input is cut at FORWARD_START at parse time, before any feature
is computed, and ``require_forward`` refuses a frame that still holds an earlier row.

Differences from the C1 development pipeline, stated so they are not mistaken for drift:
nominal 2y/10y come from the Treasury nominal curve CSVs (the C1 run used the CC0 factanker
mirror of the same Treasury series), and every rolling feature restarts at FORWARD_START, so
the first ~4-6 weeks of forward days have NaN features and get no prediction.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ml.benchmark import research as R
from ml.benchmark.data import H1Bars, daily_from_h1, symbol_table
from ml.forward.gbpusd_c1 import FEATURES, FORWARD_START, ForwardLogError

START_TS = pd.Timestamp(FORWARD_START, tz="UTC")


def require_forward(index: pd.DatetimeIndex, what: str) -> None:
    if len(index) and index.min() < START_TS:
        raise ForwardLogError(f"{what} holds data dated {index.min()} before FORWARD_START {FORWARD_START}")


def load_forward_h1(root: Path, symbol: str) -> H1Bars:
    files = sorted((Path(root) / symbol / "60").glob("*.parquet"))
    parts = [pd.read_parquet(f) for f in files]
    df = (
        pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["time", "open", "high", "low", "close"])
    )
    idx = pd.to_datetime(df.pop("time"), unit="s", utc=True)
    df.index = idx
    keep = df.index >= START_TS  # cut before anything else touches the frame
    df = df[keep].sort_index()
    df = df[~df.index.duplicated(keep="last")][["open", "high", "low", "close"]].astype(float)
    require_forward(df.index, f"{symbol} H1")
    return H1Bars(symbol, df, str(root), len(idx), int((~keep).sum()), 0, "")


def _treasury(folder: Path, kind: str, cols: dict[str, str]) -> pd.DataFrame:
    parts = []
    for f in sorted(Path(folder).glob(f"{kind}_*.csv")):
        d = pd.read_csv(f)
        if d.empty:
            continue
        d.index = pd.to_datetime(d["Date"], format="%m/%d/%Y", utc=True)
        parts.append(d[[c for c in cols if c in d.columns]].rename(columns=cols))
    if not parts:
        return pd.DataFrame(columns=list(cols.values()), index=pd.DatetimeIndex([], tz="UTC"), dtype=float)
    out = pd.concat(parts).sort_index()
    out = out[out.index >= START_TS]
    require_forward(out.index, f"Treasury {kind}")
    return out[~out.index.duplicated(keep="last")].astype(float)


def build(mirror: Path, primary: Path, cot: pd.DataFrame) -> pd.DataFrame:
    """One row per forward day: ``day``, ``close`` and the 23 frozen C1 features (NaN until warm)."""
    bars = load_forward_h1(mirror, "GBPUSD")
    if bars.frame.empty:
        return pd.DataFrame(columns=["day", "close", *FEATURES])
    daily, _ = daily_from_h1(bars)
    t = symbol_table(daily, "GBPUSD", horizons=(1,)).set_index("date")
    f = R.intraday_features(bars.frame, daily)
    for c in ("h1_ret1", "h1_ret4", "range_d", "close_loc"):
        t[c] = f[c]
    xau, xag = (daily_from_h1(load_forward_h1(mirror, s))[0]["close"] for s in ("XAUUSD", "XAGUSD"))
    gsr = np.log(xau / xag).dropna()
    t["gsr_d1"], t["gsr_d5"] = gsr.diff(1).reindex(t.index), gsr.diff(5).reindex(t.index)
    nom = _treasury(Path(primary) / "treasury", "nominal", {"2 Yr": "y2", "10 Yr": "y10"})
    real = _treasury(Path(primary) / "treasury", "real", {"10 YR": "real10"})
    yy = nom.join(real, how="outer")
    yy["slope"], yy["be10"] = yy["y10"] - yy["y2"], yy["y10"] - yy["real10"]
    yy = yy.shift(1)
    for col in ("y2", "y10", "slope", "real10", "be10"):
        for k in (1, 5):
            s = yy[col].diff(k)
            t[f"{col}_d{k}"] = s.reindex(sorted(set(s.index) | set(t.index))).ffill(limit=3).reindex(t.index)
    cot_f = cot[pd.to_datetime(cot["As of Date in Form YYYY-MM-DD"], utc=True) >= START_TS]
    c = R.cot_features(cot_f, "GBPUSD", t.index)
    for col in c.columns:
        t[col] = c[col]
    t["close"] = daily["close"].reindex(t.index)
    return t.reset_index(names="day")[["day", "close", *FEATURES]]


__all__ = ["START_TS", "build", "load_forward_h1", "require_forward"]
