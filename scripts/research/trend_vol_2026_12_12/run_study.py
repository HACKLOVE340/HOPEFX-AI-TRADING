"""Run the ten pre-registered trend trials (PREREG.md). Research only: registers nothing.

From the repository root:

    PYTHONPATH=. python scripts/research/trend_vol_2026_12_12/run_study.py check     # data + cutoff only
    PYTHONPATH=. python scripts/research/trend_vol_2026_12_12/run_study.py run       # once; appends to the ledger

`run` refuses if results.jsonl already exists, so the study cannot be rerun on
top of its own result. Every series is cut before 2024-07-10 right after it is
loaded, and the run stops if a later bar survives.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from ml.benchmark.data import FROZEN_TEST_START
from ml.cached_series import clean_since, load_cached_daily
from ml.validation import trial_ledger
from ml.validation.multiple_testing import holm_adjust
from ml.validation.selection_bias import Unmeasured, deflated_sharpe_from_moments, moments

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
RESULTS = HERE / "results.jsonl"
SUMMARY = HERE / "summary.json"
LEDGER = ROOT / trial_ledger.DEFAULT_LEDGER
PREREG_SHA256 = "a175130ef737edd6055195dedd4c17b6518cc1a4ea543099c5a0e5dc69263c6d"

CUTOFF = pd.Timestamp(FROZEN_TEST_START, tz="UTC")
COST = 4.106e-4  # per unit of position traded, each side (paper_evidence measured cost)
STRESS_COST = 25e-4  # crypto stress, per side
TARGET_VOL = 0.10
MAX_LEVERAGE = 2.0
REGIME_SKIP_ABOVE = 0.80
BLOCK_DAYS = 20
RESAMPLES = 5000
SEED = 20261212


@dataclass(frozen=True)
class Series:
    key: str
    symbol: str
    timeframe: str
    bars_per_day: int
    bars_per_year: int
    lookback: int
    days_per_year: int


SERIES = (
    Series("XAU-D1", "XAUUSD", "D1", 1, 252, 252, 252),
    Series("BTC-D1", "BTCUSD", "D1", 1, 365, 365, 365),
    Series("ETH-D1", "ETHUSD", "D1", 1, 365, 365, 365),
    Series("BTC-H4", "BTCUSD", "H4", 6, 2190, 180, 365),
    Series("ETH-H4", "ETHUSD", "H4", 6, 2190, 180, 365),
)


# ------------------------------------------------------------------ data
def _cut(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame[frame.index < CUTOFF]
    if len(out) and out.index.max() >= CUTOFF:
        raise RuntimeError("sealed-window bar survived the cut")
    return out


def load(series: Series) -> tuple[pd.Series, dict]:
    if series.timeframe == "D1":
        cs = load_cached_daily(series.symbol, since=clean_since(series.symbol), exclude_flat=True)
        frame = cs.frame
        info = {"source": str(Path(cs.source).relative_to(ROOT)), "flat_dropped": cs.flat_dropped}
    else:
        path = ROOT / "data" / "approved_sources" / "ohlcv" / f"{series.symbol}_H4.csv.gz"
        raw = pd.read_csv(path)
        raw.index = pd.to_datetime(raw["timestamp_utc"], utc=True)
        raw = raw[raw.index >= pd.Timestamp(clean_since(series.symbol), tz="UTC")]
        frame = raw
        info = {"source": str(path.relative_to(ROOT)), "flat_dropped": 0}
    frame = frame.sort_index()
    dups = int(frame.index.duplicated().sum())
    frame = frame[~frame.index.duplicated(keep="first")]
    frame = _cut(frame)
    close = frame["close"].astype(float)
    if not np.isfinite(close).all() or (close <= 0).any():
        raise RuntimeError(f"{series.key}: non-finite or non-positive close")
    step = pd.Timedelta(hours=4) if series.timeframe == "H4" else None
    gaps = int(((close.index.to_series().diff() > step).sum()) if step is not None else 0)
    info.update(
        {
            "bars": int(len(close)),
            "first": str(close.index.min()),
            "last": str(close.index.max()),
            "duplicates_dropped": dups,
            "h4_gaps": gaps,
            "sha256_close": hashlib.sha256(close.to_numpy().tobytes()).hexdigest(),
        }
    )
    if close.index.max() >= CUTOFF:
        raise RuntimeError("sealed-window bar survived the cut")
    return close, info


# ------------------------------------------------------------------ rules
def build(series: Series, close: pd.Series) -> pd.DataFrame:
    ret = close.pct_change()
    days = series.bars_per_day
    # NaN until min_periods is filled is the intended warm-up (code analyzer: healer: ignore).
    var = (ret**2).ewm(com=60 * days, min_periods=60 * days).mean()  # healer: ignore
    sigma = np.sqrt(var * series.bars_per_year)  # healer: ignore
    signal = np.sign(close / close.shift(series.lookback) - 1.0)
    size = np.minimum(TARGET_VOL / sigma, MAX_LEVERAGE)
    window = 3 * series.bars_per_year
    regime = sigma.rolling(window, min_periods=series.bars_per_year).rank(pct=True)
    frame = pd.DataFrame({"ret": ret, "sigma": sigma, "signal": signal, "size": size, "q": regime})
    frame["T1"] = frame["signal"] * frame["size"]
    frame["T2"] = frame["T1"].where(frame["q"] <= REGIME_SKIP_ABOVE, 0.0)
    frame["B1"] = 1.0
    frame["B2"] = frame["size"]
    frame["B0"] = 0.0
    ready = frame[["sigma", "signal", "size", "q"]].notna().all(axis=1)
    first = ready.idxmax() if ready.any() else None
    if first is None:
        raise RuntimeError(f"{series.key}: no bar has every input")
    return frame.loc[first:]


def bar_pnl(frame: pd.DataFrame, col: str, cost: float) -> pd.Series:
    """Net P&L of each bar: position decided at t-1 earns r_t; the change from t-2 to t-1 is paid at t."""
    w = frame[col]
    held = w.shift(1)
    traded = (w.shift(1) - w.shift(2).fillna(0.0)).abs()
    pnl = held * frame["ret"] - cost * traded
    return pnl.iloc[1:]


def daily(pnl: pd.Series) -> pd.Series:
    return pnl.groupby(pnl.index.floor("D")).sum()  # healer: ignore


def sharpe(x: np.ndarray, per_year: int) -> float:
    sd = float(np.std(x, ddof=1))
    return float(np.mean(x) / sd * math.sqrt(per_year)) if sd > 0 else float("nan")


def trades(frame: pd.DataFrame, col: str, cost: float) -> list[float]:
    """Net return of each maximal same-sign run of the position, costs of opening, resizing and closing included."""
    w = frame[col].to_numpy()
    r = frame["ret"].to_numpy()
    out: list[float] = []
    current = 0.0
    sign = 0
    prev = 0.0
    for t in range(len(w) - 1):
        wt = 0.0 if not np.isfinite(w[t]) else w[t]
        s = int(np.sign(wt))
        if s != sign:
            if sign != 0:
                current -= cost * abs(prev)  # close the old trade
                out.append(current)
            current = -cost * abs(wt) if s != 0 else 0.0
            sign = s
        elif s != 0:
            current -= cost * abs(wt - prev)
        if s != 0:
            current += wt * r[t + 1]
        prev = wt
    if sign != 0:
        out.append(current)  # still open at the end: no exit cost charged
    return out


def block_bootstrap_p(cand: np.ndarray, base: np.ndarray, per_year: int, rng: np.random.Generator) -> float:
    n = len(cand)
    starts_max = n - BLOCK_DAYS
    n_blocks = math.ceil(n / BLOCK_DAYS)
    at_or_below = 0
    for _ in range(RESAMPLES):
        starts = rng.integers(0, starts_max + 1, size=n_blocks)
        idx = (starts[:, None] + np.arange(BLOCK_DAYS)[None, :]).ravel()[:n]
        if sharpe(cand[idx], per_year) - sharpe(base[idx], per_year) <= 0:
            at_or_below += 1
    return (1 + at_or_below) / (RESAMPLES + 1)


def max_drawdown(x: np.ndarray) -> float:
    equity = np.cumsum(x)
    return float(np.min(equity - np.maximum.accumulate(equity)))


# ------------------------------------------------------------------ run
def check() -> dict:
    report = {}
    for s in SERIES:
        close, info = load(s)
        frame = build(s, close)
        info["scored_first"] = str(frame.index[1])
        info["scored_years"] = round(len(daily(bar_pnl(frame, "B2", COST))) / s.days_per_year, 2)
        report[s.key] = info
    return report


def run() -> None:
    if RESULTS.exists():
        raise SystemExit("results.jsonl exists: the study has already run once")
    actual = hashlib.sha256((HERE / "PREREG.md").read_bytes()).hexdigest()
    if actual != PREREG_SHA256:
        raise SystemExit("PREREG.md changed since it was committed")
    code_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    rng = np.random.default_rng(SEED)
    rows = []
    data_info = {}
    for s in SERIES:
        close, info = load(s)
        data_info[s.key] = info
        frame = build(s, close)
        crypto = s.symbol != "XAUUSD"
        base = {b: daily(bar_pnl(frame, b, COST)).to_numpy() for b in ("B1", "B2")}
        for trial in ("T1", "T2"):
            d = daily(bar_pnl(frame, trial, COST))
            x = d.to_numpy()
            thirds = np.array_split(x, 3)
            tr = trades(frame, trial, COST)
            tr_stress = trades(frame, trial, STRESS_COST) if crypto else None
            stress_daily = daily(bar_pnl(frame, trial, STRESS_COST)).to_numpy() if crypto else None
            m = moments(list(x))
            rows.append(
                {
                    "trial": f"{trial}-{s.key}",
                    "series": s.key,
                    "rule": trial,
                    "days": int(len(x)),
                    "first_day": str(d.index.min().date()),
                    "last_day": str(d.index.max().date()),
                    "sharpe": sharpe(x, s.days_per_year),
                    "sharpe_B1": sharpe(base["B1"], s.days_per_year),
                    "sharpe_B2": sharpe(base["B2"], s.days_per_year),
                    "sharpe_stress": sharpe(stress_daily, s.days_per_year) if crypto else None,
                    "sharpe_thirds": [sharpe(t, s.days_per_year) for t in thirds],
                    "annual_return": float(np.mean(x) * s.days_per_year),
                    "max_drawdown": max_drawdown(x),
                    "max_drawdown_B2": max_drawdown(base["B2"]),
                    "trades": len(tr),
                    "expectancy": float(np.mean(tr)) if tr else float("nan"),
                    "expectancy_t": float(np.mean(tr) / (np.std(tr, ddof=1) / math.sqrt(len(tr))))
                    if len(tr) > 2
                    else float("nan"),
                    "hit_rate": float(np.mean(np.array(tr) > 0)) if tr else float("nan"),
                    "expectancy_stress": float(np.mean(tr_stress)) if tr_stress else None,
                    "turnover_per_year": float(
                        (frame[trial].diff().abs().sum()) / (len(frame) / s.bars_per_year)
                    ),  # healer: ignore
                    "time_in_market": float((frame[trial] != 0).mean()),
                    "p_vs_B2": block_bootstrap_p(x, base["B2"], s.days_per_year, rng),
                    "_daily_sharpe": float(m.mean / m.std),
                    "_n": int(m.n),
                    "_skew": float(m.skew),
                    "_kurt": float(m.kurtosis),
                }
            )

    for row, adj in zip(rows, holm_adjust([r["p_vs_B2"] for r in rows]), strict=True):
        row["p_holm"] = adj

    for row in rows:
        trial_ledger.append(
            LEDGER,
            {
                "lane": "trend-vol-2026-12-12",
                "trial": row["trial"],
                "code_sha256": code_sha,
                "prereg_sha256": PREREG_SHA256,
                "cost_bps_side": COST * 1e4,
                "frequency": "daily",
            },
            {"sharpe": row["_daily_sharpe"], "n_obs": float(row["_n"]), "skew": row["_skew"], "kurtosis": row["_kurt"]},
        )
    ledger = trial_ledger.distinct_trials(LEDGER)
    ledger_sharpes = [float(r["metrics"]["sharpe"]) for r in ledger]
    var_ledger = float(np.var(ledger_sharpes, ddof=1))
    var_family = float(np.var([r["_daily_sharpe"] for r in rows], ddof=1))

    t1 = {r["series"]: r["sharpe"] for r in rows if r["rule"] == "T1"}
    for row in rows:
        for label, n, var in (("dsr_ledger", len(ledger), var_ledger), ("dsr_family", len(rows), var_family)):
            res = deflated_sharpe_from_moments(
                sharpe=row["_daily_sharpe"], n_obs=row["_n"], skew=row["_skew"], kurtosis=row["_kurt"],
                n_trials=n, trial_sharpe_variance=var,
            )  # fmt: skip
            row[label] = None if isinstance(res, Unmeasured) else float(res.value)
        crypto = not row["series"].startswith("XAU")
        checks = {
            "1_holm": row["p_holm"] < 0.05,
            "2_sharpe": row["sharpe"] >= 0.30 and row["sharpe"] > row["sharpe_B1"],
            "3_expectancy": row["expectancy"] > 0 and (not crypto or (row["expectancy_stress"] or -1) > 0),
            "4_dsr": (row["dsr_ledger"] or 0.0) >= 0.95,
            "5_thirds": all(s > 0 for s in row["sharpe_thirds"]),
            "6_trades": row["trades"] >= 30,
            "7_t2_beats_t1": row["rule"] == "T1" or row["sharpe"] > t1[row["series"]],
        }
        row["checks"] = checks
        row["pass"] = all(checks.values())

    with RESULTS.open("w") as fh:
        for row in rows:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    passed = [r["trial"] for r in rows if r["pass"]]
    summary = {
        "prereg_sha256": PREREG_SHA256,
        "code_sha256": code_sha,
        "data": data_info,
        "ledger_trials_after_run": len(ledger),
        "passed": passed,
        "verdict": "development evidence, sealed test needed" if passed else "no development evidence",
    }
    SUMMARY.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "check":
        print(json.dumps(check(), indent=2, sort_keys=True))
    elif cmd == "run":
        run()
    else:
        raise SystemExit(f"unknown command {cmd!r}")
