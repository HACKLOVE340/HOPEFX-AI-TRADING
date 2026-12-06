"""Loaders for the downloaded Hugging Face XAUUSD datasets (research only).

Every file is read with pandas/pyarrow as data; nothing from a download is executed.
Every frame is cut at the frozen-test-split boundary immediately after parsing.
"""

from __future__ import annotations

import glob
import hashlib
import io
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ml.benchmark.data import FROZEN_TEST_START_TS

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / ".cache" / "hf"

#: Pinned revisions actually downloaded.
SOURCES = {
    "oanda": ("bunqi/OANDA_XAUUSD_Gold", "aeec698ea5214c9a7dcfd8b47767cafade68e1b2"),
    "vichetkao": ("vichetkao/xauusd_dataset_2026", "72e87ef64dbdf592ccd7adc169a60ca620b0dce4"),
    "zombitx64": ("ZombitX64/xauusd-gold-price-historical-data-2004-2025", "ff6469dc91bad67f3ceea3f1b5e3df1224f26ba7"),
    "alshahri": ("alshahri/xauusd-h1-bid-2019-01-01-2023-05-30", "ce6ca77cbfd61691b512dcf7a22badcba9bbd095"),
    "jonus_data": ("JonusNattapong/xauusd-dataset", "b514ff412d0149dd4533475cbffb71311d35e10f"),
    "jonus_full": ("JonusNattapong/xauusd-dataset", "b514ff412d0149dd4533475cbffb71311d35e10f"),
}

COLS = ["open", "high", "low", "close", "volume"]


@dataclass
class Bars:
    name: str
    frame: pd.DataFrame  # UTC DatetimeIndex = bar OPEN time, columns COLS
    kind: str  # "H1" or "D1"
    rows_read: int
    rows_after_cutoff_dropped: int
    duplicates_dropped: int
    files_sha256: str


def _sha_files(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(p.name.encode())
        h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def _finish(name: str, df: pd.DataFrame, kind: str, paths: list[Path]) -> Bars:
    df = df[COLS].astype(float)
    df = df.sort_index()
    n_read = len(df)
    df = df[df.index < FROZEN_TEST_START_TS]  # frozen split never read past here
    n_cut = n_read - len(df)
    dup = df.index.duplicated(keep="first")
    df = df[~dup]
    return Bars(name, df, kind, n_read, n_cut, int(dup.sum()), _sha_files(paths))


def load_oanda_h1() -> Bars:
    paths = [Path(p) for p in sorted(glob.glob(str(CACHE / "bunqi__OANDA_XAUUSD_Gold" / "60" / "*.parquet")))]
    df = pd.concat([pd.read_parquet(p) for p in paths], ignore_index=True)
    df.index = pd.to_datetime(df["time"], unit="s", utc=True)
    return _finish("oanda", df, "H1", paths)


def load_vichetkao_h1() -> Bars:
    p = CACHE / "vichetkao__xauusd_dataset_2026" / "data" / "bars_reference" / "xauusd_H1.parquet"
    df = pd.read_parquet(p)
    df.index = pd.DatetimeIndex(df["time_utc"]).tz_convert("UTC")
    df["volume"] = df["tick_volume"].fillna(0.0)
    return _finish("vichetkao", df, "H1", [p])


def load_zombit_h1(tz: str = "UTC") -> Bars:
    """Clock of the source is undocumented; `tz` is the assumed wall clock."""
    p = CACHE / "ZombitX64__xauusd-gold-price-historical-data-2004-2025" / "XAU_1h_data.jsonl"
    df = pd.read_json(p, lines=True)
    t = pd.to_datetime(df["Date"], format="%Y.%m.%d %H:%M")
    t = (
        t.dt.tz_localize(tz, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
        if tz != "UTC"
        else t.dt.tz_localize("UTC")
    )
    df = df.rename(columns=str.lower)
    df.index = pd.DatetimeIndex(t)
    df = df[df.index.notna()]
    return _finish("zombitx64", df, "H1", [p])


def load_alshahri_h1() -> Bars:
    p = CACHE / "alshahri__xauusd-h1-bid-2019-01-01-2023-05-30" / "xauusd-h1-bid-2019-01-01-2023-05-30.csv"
    df = pd.read_csv(p)
    df.index = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    return _finish("alshahri", df, "H1", [p])


def load_jonus_daily(which: str) -> Bars:
    fn = {"jonus_data": "XAUUSD_data.csv", "jonus_full": "XAUUSD_full_dataset.csv"}[which]
    p = CACHE / "JonusNattapong__xauusd-dataset" / fn
    df = pd.read_csv(p).rename(columns=str.lower)
    df.index = pd.to_datetime(df["date"]).dt.tz_localize("UTC")
    return _finish(which, df, "D1", [p])


def load_reference(since: str | None = "2020-01-01") -> pd.DataFrame:
    from ml.cached_series import load_cached_daily

    s = load_cached_daily("XAUUSD", exclude_flat=True)
    f = s.frame
    f = f[f.index < FROZEN_TEST_START_TS]
    if since:
        f = f[f.index >= pd.Timestamp(since, tz="UTC")]
    return f[COLS].astype(float)


BOUNDARIES = ("00:00UTC", "21:00UTC", "22:00UTC", "17:00NY")


def to_daily(h1: pd.DataFrame, boundary: str, shift_days: int = 0) -> pd.DataFrame:
    """Aggregate H1 bars (index = open time) into sessions ending at `boundary`.

    Session key = calendar date of (bar close time − boundary − 1µs), plus `shift_days`.
    """
    close_t = h1.index + pd.Timedelta(hours=1)
    if boundary.endswith("NY"):
        hh = int(boundary[:2])
        local = close_t.tz_convert("America/New_York")
        key = (local - pd.Timedelta(hours=hh) - pd.Timedelta(microseconds=1)).tz_localize(None).normalize()
    else:
        hh = int(boundary[:2])
        key = (close_t - pd.Timedelta(hours=hh) - pd.Timedelta(microseconds=1)).tz_localize(None).normalize()
    key = key + pd.Timedelta(days=shift_days)
    g = h1.groupby(key)
    d = pd.DataFrame(
        {
            "open": g["open"].first(),
            "high": g["high"].max(),
            "low": g["low"].min(),
            "close": g["close"].last(),
            # groupby().sum() skips NaN; loaders fill missing volume before this point
            "volume": g["volume"].sum(),  # healer: ignore: groupby sum skips NaN
            "n_bars": g["close"].size(),
        }
    )
    d.index = pd.DatetimeIndex(d.index).tz_localize("UTC")
    d = d[d.index.dayofweek < 5]
    return d


def integrity(df: pd.DataFrame) -> dict:
    o, h, lo, c = (df[k] for k in ("open", "high", "low", "close"))
    viol = (h < np.maximum(o, c) - 1e-9) | (lo > np.minimum(o, c) + 1e-9) | (h < lo)
    nonpos = (df[["open", "high", "low", "close"]] <= 0).any(axis=1)
    return {
        "bars": int(len(df)),
        "ohlc_violations": int(viol.sum()),
        "ohlc_violation_share": float(viol.mean()) if len(df) else float("nan"),
        "non_positive": int(nonpos.sum()),
        "first": str(df.index.min()),
        "last": str(df.index.max()),
    }


def frame_sha256(df: pd.DataFrame) -> str:
    buf = io.BytesIO()
    np.save(buf, df.index.asi8)
    np.save(buf, df[["open", "high", "low", "close"]].to_numpy(float))
    return hashlib.sha256(buf.getvalue()).hexdigest()


def dump(obj) -> str:
    return json.dumps(obj, indent=1, default=str)
