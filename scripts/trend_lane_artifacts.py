"""ml-pipeline steps 1-8 artifacts for the trend-signal lane (no model is fitted here).

Builds a month-end panel over the widened universe (8 platform symbols + XAGUSD from approved /
mirror H1, plus 12 bunqi CFD mirrors: rates, indices, energy, copper), development rows only
(every bar before 2024-07-10), and writes `ml_pipeline_trend/` profile, figures and record.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "ml_pipeline"))

import guard
import numpy as np
import pandas as pd

from ml.benchmark import premia as P
from ml.benchmark import research as R
from ml.benchmark.data import FROZEN_TEST_START_TS, daily_from_h1, load_h1
from ml.benchmark.harness import DEFAULT_SYMBOLS
from ml.trainers.direction import purged_walk_forward

STATE = REPO / "research/trend_lane/ml_pipeline"
RAW = Path("/home/user/HOPEFX-AI-TRADING/data/approved_sources/raw")
MIRROR = REPO / ".cache/hf-data"
EXTRA = (
    "XAGUSD",
    "SPX500",
    "US2000",
    "DE30",
    "UK100",
    "EU50",
    "US2Y",
    "US10Y",
    "US30Y",
    "WTI",
    "BRENT",
    "NATGAS",
    "COPPER",
)
HORIZONS = (1, 3, 6, 12)


def closes() -> pd.DataFrame:
    out = {}
    for s in DEFAULT_SYMBOLS:
        out[s] = daily_from_h1(load_h1(s, raw_dir=RAW))[0]["close"]
    for s in EXTRA:
        bars = R.load_mirror_h1(s, MIRROR)
        d, _ = daily_from_h1(bars)
        out[s] = d["close"]
    c = pd.DataFrame(out).sort_index()
    assert c.index.max() < FROZEN_TEST_START_TS
    return c


def panel(c: pd.DataFrame) -> pd.DataFrame:
    r = P.returns(c)
    vol = P.ewma_vol(r)
    me = P.month_ends(c.index)
    lc = np.log(c.ffill()).reindex(me)  # healer: ignore: assumes close > 0; ffill carries the last observed price
    dvol = (vol / np.sqrt(252)).reindex(me)  # daily vol at the decision date
    macd = P.macd_trend(c).shift(-1) * vol / P.TARGET  # lookahead-ok: undo the t+1 shift and sizing: signal known at t
    rows = []
    for s in c.columns:
        f = pd.DataFrame(index=me)
        for m in (1, 3, 6, 12):
            # sqrt(21 * m), m a positive month count
            f[f"vnret_{m}m"] = (lc[s] - lc[s].shift(m)) / (dvol[s] * np.sqrt(21 * m))  # healer: ignore
        f["macd"] = macd[s].reindex(me)
        for h in HORIZONS:
            f[f"tgt_{h}m"] = (lc[s].shift(-h) - lc[s]) / (dvol[s] * np.sqrt(21 * h))
        f["symbol"], f["date"] = s, me
        rows.append(f)
    p = pd.concat(rows, ignore_index=True)
    return p.dropna(subset=["vnret_12m", "macd", "tgt_1m"])


def main() -> int:
    c = closes()
    p = panel(c)
    df = p.drop(columns=["symbol"]).copy()
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
    df["asset_id"] = pd.factorize(p["symbol"])[0]
    guard.profile(df, target="tgt_1m", time_col="date", group_col=None, state_dir=STATE)
    guard.eda_figures(
        df.drop(columns=["tgt_3m", "tgt_6m", "tgt_12m"]), target="tgt_1m", time_col="date", state_dir=STATE
    )
    plt = guard._plt()
    dates = np.sort(df["date"].unique())
    f, ax = plt.subplots(figsize=(9, 3.5))
    folds = list(purged_walk_forward(len(dates), horizon=12, n_folds=5, min_train=60, embargo=1))
    for k, (tr, va) in enumerate(folds):
        ax.barh(
            k, (dates[tr[-1]] - dates[tr[0]]).astype("timedelta64[D]").astype(int), left=dates[tr[0]], color="tab:blue"
        )
        ax.barh(
            k,
            (dates[va[-1]] - dates[va[0]]).astype("timedelta64[D]").astype(int),
            left=dates[va[0]],
            color="tab:orange",
        )
    ax.set_yticks(range(len(folds)))
    ax.set_title("Trend lane: purged walk-forward on month-ends (purge 12 months, embargo 1)")
    guard.fig(
        4,
        "walk_forward_split",
        f,
        f"{len(folds)} expanding folds over {len(dates)} month-ends and {df['asset_id'].nunique()} assets; purge = "
        "12 months (the longest target horizon), embargo 1 month; split by date, all assets together.",
        STATE,
    )
    p.to_parquet(REPO / ".cache/trend_panel.parquet")
    print(len(p), p["symbol"].nunique(), p["date"].min(), p["date"].max())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
