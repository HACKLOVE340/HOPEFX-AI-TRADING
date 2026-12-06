"""Daily realized measures for XAUUSD from intraday bars (research only; registers nothing).

Single loader path. Every source is cut at the sealed window (FROZEN_TEST_START_TS, 2024-07-10
00:00 UTC) immediately after parsing and before anything is cached; the session that the seal
truncates (labelled 2024-07-10) and everything after it is dropped.

Session convention (matches the previous study's D1 alignment "21:00UTC", shift 1): a session
labelled D covers marks with end time in (D-1 21:00 UTC, D 21:00 UTC]. Weekend-labelled sessions
(the Friday-evening winter hour, keyed Saturday) are dropped, as in the previous study.

Returns: last price on a 5-minute grid (marks = right edge of each 5-minute bucket, i.e. the last
1-minute close at or before the mark). A return whose two marks are more than GAP_MIN minutes
apart is a GAP return (daily break, weekend, holiday or a data hole) and is kept separately from
the intraday returns. Total variance = RV (intraday) + GAP; the sum of all of a session's returns
is its close-to-close log return.
"""

from __future__ import annotations

import glob
import hashlib
import io
from pathlib import Path

import numpy as np
import pandas as pd

from ml.benchmark.data import FROZEN_TEST_START_TS

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / ".cache" / "hf"
OANDA = ("bunqi/OANDA_XAUUSD_Gold", "aeec698ea5214c9a7dcfd8b47767cafade68e1b2")
DUKA = ("Henrik404/dukascopy-ticks", "5b39dfc0a8f0eb7196bf092807aba9a15912d54a")
SEAL = FROZEN_TEST_START_TS
GAP_MIN = 15.0
FULL_N5 = 264  # 22 hours x 12 five-minute returns: the shortest regular session (Monday, winter)
COVERAGE_MIN = 0.80  # declared: drop a session with fewer than 80% of FULL_N5 intraday returns
START = "2010-01-01"  # previous study validated OANDA from 2010


def _sha_files(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(p.name.encode())
        h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def load_oanda_m1() -> tuple[pd.Series, dict]:
    """1-minute closes indexed by bar CLOSE time (open + 1 min)."""
    paths = [Path(p) for p in sorted(glob.glob(str(CACHE / "bunqi__OANDA_XAUUSD_Gold" / "1" / "*.parquet")))]
    parts, n_read = [], 0
    for p in paths:
        m = pd.read_parquet(p, columns=["time", "close"])
        n_read += len(m)
        t = pd.to_datetime(m["time"], unit="s", utc=True)
        keep = t < SEAL  # seal: cut immediately after parsing
        parts.append(pd.Series(m["close"].to_numpy(float)[keep.to_numpy()], index=t[keep] + pd.Timedelta(minutes=1)))
    s = pd.concat(parts).sort_index()
    dup = s.index.duplicated(keep="first")
    s = s[~dup]
    return s, {"files": len(paths), "rows_read": n_read, "rows_kept": int(len(s)), "duplicates": int(dup.sum()),
               "files_sha256": _sha_files(paths)}  # fmt: skip


def load_duka_m1() -> tuple[pd.Series, dict]:
    """1-minute last mid (Dukascopy ticks, aggregated by fetch_dukascopy.py) indexed by minute CLOSE time."""
    paths = [Path(p) for p in sorted(glob.glob(str(CACHE / "duka_m1" / "XAUUSD_*.parquet")))]
    parts = []
    for p in paths:
        m = pd.read_parquet(p, columns=["close"])
        m = m[m.index < SEAL]
        parts.append(pd.Series(m["close"].to_numpy(float), index=m.index + pd.Timedelta(minutes=1)))
    s = pd.concat(parts).sort_index()
    s = s[~s.index.duplicated(keep="first")]
    return s, {"files": len(paths), "rows_kept": int(len(s)), "files_sha256": _sha_files(paths)}


def session_key(t: pd.DatetimeIndex) -> pd.DatetimeIndex:
    k = (t - pd.Timedelta(hours=21) - pd.Timedelta(microseconds=1)).tz_localize(None).normalize() + pd.Timedelta(days=1)
    return pd.DatetimeIndex(k).tz_localize("UTC")


def daily_measures(m1: pd.Series, start: str = START, gap_min: float = GAP_MIN) -> pd.DataFrame:
    """Per-session realized measures from 1-minute closes (index = close time)."""
    m1 = m1[(m1.index >= pd.Timestamp(start, tz="UTC") - pd.Timedelta(days=7)) & (m1.index < SEAL)]
    n_min = m1.groupby(session_key(m1.index)).size()
    c5 = m1.resample("5min", label="right", closed="right").last().dropna()
    r = np.log(c5).diff()
    el = c5.index.to_series().diff().dt.total_seconds().to_numpy() / 60.0
    r = r.iloc[1:]
    el = el[1:]
    gap = el > gap_min
    key = session_key(r.index)
    rv = r.to_numpy()
    intra = np.where(gap, np.nan, rv)
    df = pd.DataFrame({"r": rv, "ri": intra, "gap": gap, "key": key})
    # bipower: adjacent intraday returns in the same session, both non-gap
    prev = np.r_[np.nan, intra[:-1]]
    same = np.r_[False, key[1:] == key[:-1]]
    df["bp"] = np.where(same, np.abs(intra) * np.abs(prev), np.nan)
    g = df.groupby("key")
    out = pd.DataFrame(
        {
            "rv": g["ri"].apply(lambda x: np.nansum(x**2)),
            "rs_pos": g["ri"].apply(lambda x: np.nansum(np.where(x > 0, x**2, 0.0))),
            "rs_neg": g["ri"].apply(lambda x: np.nansum(np.where(x < 0, x**2, 0.0))),
            "bpv_raw": g["bp"].apply(np.nansum),
            "n5": g["ri"].apply(lambda x: int(np.isfinite(x).sum())),
            "n_bp": g["bp"].apply(lambda x: int(np.isfinite(x).sum())),
            "gap2": df.assign(g2=np.where(df["gap"], df["r"] ** 2, 0.0)).groupby("key")["g2"].sum(),
            "n_gap": g["gap"].sum().astype(int),
            "r_cc": g["r"].sum(),
        }
    )
    out["bpv"] = (np.pi / 2) * out["bpv_raw"] * out["n5"] / out["n_bp"].clip(lower=1)
    out["n_min"] = n_min.reindex(out.index).fillna(0).astype(int)
    out["rv_total"] = out["rv"] + out["gap2"]
    out = out[
        (out.index >= pd.Timestamp(start, tz="UTC")) & (out.index < SEAL)
    ]  # drops the truncated 2024-07-10 session
    out["weekend"] = out.index.dayofweek >= 5
    out["coverage"] = out["n5"] / FULL_N5
    out["missing_minutes"] = (FULL_N5 * 5 - out["n_min"]).clip(lower=0)
    return out.drop(columns=["bpv_raw"])


def clean(d: pd.DataFrame, coverage_min: float = COVERAGE_MIN) -> tuple[pd.DataFrame, dict]:
    wk = d["weekend"]
    low = (~wk) & (d["coverage"] < coverage_min)
    bad = (~wk) & (~low) & ~(d["rv"] > 0)
    keep = d[~wk & ~low & ~bad].drop(columns=["weekend"])
    return keep, {"sessions_built": int(len(d)), "weekend_dropped": int(wk.sum()),
                  "low_coverage_dropped": int(low.sum()), "nonpositive_rv_dropped": int(bad.sum()),
                  "kept": int(len(keep)), "first": str(keep.index.min().date()), "last": str(keep.index.max().date())}  # fmt: skip


def frame_sha256(df: pd.DataFrame, cols: list[str]) -> str:
    buf = io.BytesIO()
    np.save(buf, df.index.asi8)
    np.save(buf, df[cols].to_numpy(float))
    return hashlib.sha256(buf.getvalue()).hexdigest()


# ---------------------------------------------------------------- T10 (PREREG_ADDENDUM_T10.md): daily OHLC bars
def load_oanda_m1_ohlc() -> tuple[pd.DataFrame, dict]:
    """1-minute OHLC indexed by bar CLOSE time (open + 1 min). Same files, same seal cut at parse as load_oanda_m1."""
    paths = [Path(p) for p in sorted(glob.glob(str(CACHE / "bunqi__OANDA_XAUUSD_Gold" / "1" / "*.parquet")))]
    parts = []
    for p in paths:
        m = pd.read_parquet(p, columns=["time", "open", "high", "low", "close"])
        t = pd.to_datetime(m["time"], unit="s", utc=True)
        keep = (t < SEAL).to_numpy()  # seal: cut immediately after parsing
        f = m.loc[keep, ["open", "high", "low", "close"]].astype(float)
        f.index = t[keep] + pd.Timedelta(minutes=1)
        parts.append(f)
    s = pd.concat(parts).sort_index()
    s = s[~s.index.duplicated(keep="first")]
    return s, {"files": len(paths), "rows_kept": int(len(s)), "files_sha256": _sha_files(paths)}


def daily_ohlc(m1: pd.DataFrame, start: str = START) -> pd.DataFrame:
    """Per-session OHLC from 1-minute bars (21:00 UTC sessions, same key as daily_measures).

    open = first 1-minute open, high = max high, low = min low, close = last close of the session;
    prev_close = close of the immediately preceding session in time (any session, including a
    weekend-keyed stub), so ln(close / prev_close) is the session's close-to-close return.
    """
    m1 = m1[(m1.index >= pd.Timestamp(start, tz="UTC") - pd.Timedelta(days=7)) & (m1.index < SEAL)]
    g = m1.groupby(session_key(m1.index))
    out = pd.DataFrame(
        {"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(), "close": g["close"].last()}
    )
    out["prev_close"] = out["close"].shift(1)
    return out[(out.index >= pd.Timestamp(start, tz="UTC")) & (out.index < SEAL)]
