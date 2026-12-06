"""The benchmark's only read boundary: approved H1 bars -> daily panel, development rows only.

Frozen test split
-----------------
Every bar at or after ``FROZEN_TEST_START`` (00:00 UTC) belongs to the frozen
test split, which the owner has not opened (Gate C not approved, 2026-11-24).
:func:`load_h1` removes those bars immediately after parsing, BEFORE any
aggregation, feature or label is computed, so nothing derived from them can
reach a model or a metric. A label whose window would reach into the test
split therefore has no value and its row is dropped and counted, never filled.

Asking for bars beyond the cutoff raises :class:`FrozenTestSplitRefused`
unless ``owner_gate_c_approval`` names a human (not an automated identity). The
benchmark runner has no parameter that forwards that keyword: opening the test
split is a separate, deliberate act by the owner, not a harness option.

The cutoff is a constant here rather than a value derived from the data, so
appending new bars to a CSV cannot move it.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ml.experiment_tracker import approver_problem
from ml.trainers.direction import build_features, build_labels

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = REPO_ROOT / "data" / "approved_sources" / "raw"

#: First date of the frozen test split (UTC). Fixed by the 2026-11-24 split
#: (last 20% of the pooled symbol-days); Gate C has not been approved.
FROZEN_TEST_START = dt.date(2024, 7, 10)
FROZEN_TEST_START_TS = pd.Timestamp(FROZEN_TEST_START, tz="UTC")

CRYPTO = frozenset({"BTCUSD", "ETHUSD"})
#: H1 returns across a gap longer than this are not part of any day's RV.
MAX_GAP_HOURS = 3.0
MIN_BARS_FX = 18
MIN_BARS_CRYPTO = 22
TRAIL = 252  # trailing values that set the regime/adverse tercile thresholds


class FrozenTestSplitRefused(PermissionError):
    """A read reached the frozen test split without the owner's Gate C approval."""


class HistoryUnavailable(LookupError):
    """There is no committed H1 history for the symbol (it is reported UNMEASURED)."""


def _check_gate_c(owner_gate_c_approval: str | None) -> None:
    if owner_gate_c_approval is None:
        raise FrozenTestSplitRefused(
            f"bars on or after {FROZEN_TEST_START.isoformat()} are the frozen test split; "
            "Gate C is not approved and the benchmark does not read them"
        )
    problem = approver_problem(owner_gate_c_approval, author="ml.benchmark")
    if problem:
        raise FrozenTestSplitRefused(f"owner_gate_c_approval refused: {problem}")


@dataclass(frozen=True)
class H1Bars:
    symbol: str
    frame: pd.DataFrame  # UTC index, open/high/low/close
    path: str
    rows_read: int
    rows_dropped_frozen: int
    duplicates_dropped: int
    sha256: str  # of the bars actually returned (after the cutoff)


def raw_path(symbol: str, raw_dir: Path | str = RAW_DIR) -> Path:
    return Path(raw_dir) / f"{symbol.upper()}_H1_raw.csv"


def load_h1(
    symbol: str,
    *,
    raw_dir: Path | str = RAW_DIR,
    end: dt.date | None = None,
    owner_gate_c_approval: str | None = None,
) -> H1Bars:
    """H1 bars strictly before ``end`` (default: the frozen test start)."""
    end = end or FROZEN_TEST_START
    if end > FROZEN_TEST_START:
        _check_gate_c(owner_gate_c_approval)
    path = raw_path(symbol, raw_dir)
    if not path.is_file():
        raise HistoryUnavailable(f"no committed H1 history: {path.name} is not in {path.parent}")
    df = pd.read_csv(path)
    rows_read = len(df)
    ts = df.pop("timestamp")
    unit = "ms" if ts.abs().max() > 1e11 else "s"
    df.index = pd.to_datetime(ts, unit=unit, utc=True)
    # The cutoff is applied here, before anything else touches the frame.
    keep = df.index < pd.Timestamp(end, tz="UTC")
    dropped = int((~keep).sum())
    df = df[keep].sort_index()
    dup = df.index.duplicated(keep="last")
    df = df[~dup][["open", "high", "low", "close"]].astype(float)
    digest = hashlib.sha256(pd.util.hash_pandas_object(df, index=True).to_numpy().tobytes()).hexdigest()
    return H1Bars(symbol.upper(), df, str(path), rows_read, dropped, int(dup.sum()), digest)


def daily_from_h1(bars: H1Bars) -> tuple[pd.DataFrame, dict[str, int]]:
    """UTC-date bars with realised variance from H1 close-to-close log returns."""
    h = bars.frame
    r = np.log(h["close"]).diff()  # healer: ignore: log of H1 closes; assumes close > 0 (load_h1 does not enforce it)
    gap_h = h.index.to_series().diff().dt.total_seconds() / 3600.0
    r[gap_h > MAX_GAP_HOURS] = np.nan
    date = h.index.floor("D")
    g = h.groupby(date)
    d = pd.DataFrame(
        {
            "open": g["open"].first(),
            "high": g["high"].max(),
            "low": g["low"].min(),
            "close": g["close"].last(),
            "n_bars": g["close"].size(),
            "rv": (r**2).groupby(date).sum(min_count=1),
        }
    )
    n0 = len(d)
    if bars.symbol in CRYPTO:
        d = d[d["n_bars"] >= MIN_BARS_CRYPTO]
    else:
        d = d[(d.index.dayofweek < 5) & (d["n_bars"] >= MIN_BARS_FX)]
    n1 = len(d)
    d = d[(d["rv"] > 0) & np.isfinite(d["rv"])]
    return d, {"calendar_days": n0, "kept_after_session_rule": n1, "kept_after_rv_rule": len(d)}


def _bucket(x, q1, q2):
    x, q1, q2 = map(np.asarray, (x, q1, q2))
    return np.where(x <= q1, 0, np.where(x <= q2, 1, 2))


def _trailing_q(s: pd.Series, lag: int) -> tuple[pd.Series, pd.Series]:
    sh = s.shift(lag)
    return sh.rolling(TRAIL).quantile(1 / 3), sh.rolling(TRAIL).quantile(2 / 3)


def _fwd_mean(s: pd.Series, h: int) -> pd.Series:
    """Mean of s over t+1..t+h (NaN unless all h values are known)."""
    # Feeds only labels (y_vol{h}, reg{h}_fwd -> y_reg{h}); never a model input.
    # Proven by behaviour in tests/unit/test_ml_benchmark_features_are_causal.py.
    return s[::-1].rolling(h).mean()[::-1].shift(-1)  # lookahead-ok: label-only, see the test named above


def _next_session_weekday(dates: pd.DatetimeIndex, crypto: bool) -> pd.Series:
    """Weekday (Mon=0) of the session after each date: +1 day for crypto, +1 business day for FX.

    Depends on the date alone, never on which later days have bars, so it is
    known at t. Holidays are not modelled: an FX holiday on t+1 still reports
    t+1's weekday (the row it would have described is counted, not hidden).
    """
    idx = pd.DatetimeIndex(dates)
    nxt = idx + pd.Timedelta(days=1) if crypto else idx + pd.offsets.BDay(1)
    return pd.Series(np.asarray(nxt.dayofweek), index=idx)


#: Identifies the feature set in ledger runs. v2 (2026-12-04): ndow_* is the
#: calendar-next session's weekday; v1 read the next surviving row (a leak).
FEATURE_SET_ID = "ml.benchmark.data:v2"


VOL_X = ["lrv_d", "lrv_w", "lrv_m", "lpark", "ret_1", "ret_5", "ret_20", "absret", "negret", "lrv_d_minus_m"]
HAR_X = ["lrv_d", "lrv_w", "lrv_m"]


def symbol_table(daily: pd.DataFrame, symbol: str, *, horizons: tuple[int, ...] = (1, 5)) -> pd.DataFrame:
    """One row per symbol-day: causal features at t and every target's label.

    Features at row t use bars <= t only; ``tests/unit/test_ml_benchmark_harness.py``
    checks that by perturbing the future.
    """
    d = daily
    rv, c = d["rv"], d["close"]
    t = pd.DataFrame(index=d.index)
    t["lrv_d"] = np.log(rv)  # healer: ignore: rv > 0 and finite: daily_from_h1 keeps only such days
    # rv > 0; rolling warm-up NaN is dropped by harness dropna(subset=VOL_X)
    t["lrv_w"] = np.log(rv.rolling(5).mean())  # healer: ignore
    # rv > 0; rolling warm-up NaN is dropped by harness dropna(subset=VOL_X)
    t["lrv_m"] = np.log(rv.rolling(22).mean())  # healer: ignore
    # assumes high >= low > 0 (bars are not validated here)
    pk = np.log(d["high"] / d["low"]) ** 2 / (4 * math.log(2))  # healer: ignore
    # pk.where(pk > 0) makes non-positive values NaN on purpose; harness drops them
    t["lpark"] = np.log(pk.where(pk > 0))  # healer: ignore
    # assumes close > 0 (load_h1 does not enforce it); first row is diff() warm-up NaN
    lr = np.log(c).diff()  # healer: ignore
    # assumes close > 0 (load_h1 does not enforce it); shift warm-up NaN is dropped by harness dropna(subset=VOL_X)
    t["ret_1"], t["ret_5"], t["ret_20"] = lr, np.log(c / c.shift(5)), np.log(c / c.shift(20))  # healer: ignore
    t["absret"], t["negret"] = lr.abs(), (-lr).clip(lower=0)
    t["lrv_d_minus_m"] = t["lrv_d"] - t["lrv_m"]
    crypto = symbol in CRYPTO
    # Weekday of the calendar-next session, a function of the row's own date only
    # (it used to be the weekday of the next row that survived the session rule,
    # which depends on day t+1's bars). Labels still describe the next SURVIVING
    # session(s); see "Next-session weekday" in docs/ai/ML_BENCHMARK.md.
    dow = _next_session_weekday(d.index, crypto)
    for j in range(1, 7 if crypto else 5):
        t[f"ndow_{j}"] = (dow == j).astype(float)
    t["symbol"], t["date"] = symbol, d.index
    # rv > 0 (daily_from_h1 filter); rolling warm-up NaN is expected
    t["sq_d"] = np.sqrt(rv)  # healer: ignore
    t["sq_w"] = np.sqrt(rv.rolling(5).mean())  # healer: ignore
    t["sq_m"] = np.sqrt(rv.rolling(22).mean())  # healer: ignore
    for h in horizons:
        # vol: log mean RV over t+1..t+h (h=1: next day's log RV)
        # label: forward-window NaN at the series end is intended; harness drops it with dropna(subset=[ycol])
        t[f"y_vol{h}"] = np.log(_fwd_mean(rv, h))  # healer: ignore
        # regime: tercile of the forward h-day log mean RV vs trailing thresholds known at t
        zh = np.log(rv.rolling(h).mean())
        fwd = np.log(_fwd_mean(rv, h))
        q1, q2 = _trailing_q(zh, 0)
        t[f"z{h}"], t[f"reg{h}_q1"], t[f"reg{h}_q2"], t[f"reg{h}_fwd"] = zh, q1, q2, fwd
        t[f"reg{h}_prev"] = np.where(q1.notna(), _bucket(zh, q1, q2), np.nan)
        t[f"y_reg{h}"] = np.where(q1.notna() & fwd.notna(), _bucket(fwd, q1, q2), np.nan)
        t[f"reg{h}_rel1"], t[f"reg{h}_rel2"] = zh - q1, zh - q2
        # adverse: long-side worst excursion over t+1..t+h, tercile vs values known at t
        # minlow feeds only adv{h}_D (the HAR baseline's regression target in
        # run_bucket) and y_adv{h}; every adv{h}_* model input reads dd.shift(h).
        # Proven by behaviour in tests/unit/test_ml_benchmark_features_are_causal.py.
        minlow = d["low"][::-1].rolling(h).min()[::-1].shift(-1)  # lookahead-ok: label-only, see the test named above
        dd = np.log(c / minlow).clip(lower=0)
        aq1, aq2 = _trailing_q(dd, h)
        t[f"adv{h}_D"], t[f"adv{h}_q1"], t[f"adv{h}_q2"] = dd.where(minlow.notna()), aq1, aq2
        t[f"adv{h}_prev"] = np.where(aq1.notna(), _bucket(dd.shift(h), aq1, aq2), np.nan)
        t[f"y_adv{h}"] = np.where(aq1.notna() & minlow.notna(), _bucket(dd, aq1, aq2), np.nan)
        sw = np.sqrt(rv.rolling(h).mean() * h)
        t[f"adv{h}_rel1"], t[f"adv{h}_rel2"] = sw - aq1, sw - aq2
        t[f"adv{h}_lag"] = dd.shift(h)
        # direction: close[t+h] > close[t]; forward log return for the sign strategy
        t[f"y_dir{h}"] = build_labels(d, h)
        # forward-return label: tail NaN intended; assumes close > 0 (load_h1 does not enforce it)
        t[f"fwdret{h}"] = np.log(c.shift(-h) / c)  # healer: ignore
    f = build_features(d[["open", "high", "low", "close"]])
    for col in f.columns:
        t[f"dir_{col}"] = f[col]
    return t.reset_index(drop=True)


def regime_features(h: int) -> list[str]:
    return VOL_X + [f"z{h}", f"reg{h}_q1", f"reg{h}_q2", f"reg{h}_rel1", f"reg{h}_rel2"]


def adverse_features(h: int) -> list[str]:
    return VOL_X + ["sq_d", "sq_w", "sq_m", f"adv{h}_q1", f"adv{h}_q2", f"adv{h}_rel1", f"adv{h}_rel2", f"adv{h}_lag"]


__all__ = [
    "CRYPTO",
    "FEATURE_SET_ID",
    "FROZEN_TEST_START",
    "FrozenTestSplitRefused",
    "H1Bars",
    "HAR_X",
    "HistoryUnavailable",
    "RAW_DIR",
    "VOL_X",
    "adverse_features",
    "daily_from_h1",
    "load_h1",
    "raw_path",
    "regime_features",
    "symbol_table",
]
