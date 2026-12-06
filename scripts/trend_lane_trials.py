"""Run pre-registered trend-lane trials T1-T8 once (docs/ai/research/QUANT_TREND_LANE_2026-11-30.md).

Run with research/trend_lane/ as the working directory (python ../../scripts/trend_lane_trials.py), so the ml-pipeline hook reads this lane's record.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "scripts"))

from ml.benchmark import models
from ml.benchmark import premia as P
from ml.benchmark import research as R
from ml.benchmark.harness import BenchmarkSpec
from ml.trainers.direction import purged_walk_forward
from ml.validation import trial_ledger

FEATS = ["vnret_1m", "vnret_3m", "vnret_6m", "vnret_12m", "macd"]
SPEC = BenchmarkSpec()
TRIALS = [(f"T{i + 1}", m, h) for i, (m, h) in enumerate([(m, h) for m in ("ridge", "hgb") for h in (1, 3, 6, 12)])]


def oof_scores(panel: pd.DataFrame, kind: str, h: int) -> pd.Series:
    """Out-of-fold predictions of tgt_{h}m; folds on month-end dates, purge h, embargo 1."""
    p = panel.dropna(subset=FEATS + [f"tgt_{h}m"]).reset_index(drop=True)
    dates = np.sort(p["date"].unique())
    pos = np.searchsorted(dates, p["date"].to_numpy())
    pred = pd.Series(np.nan, index=p.index)
    x, y = p[FEATS].to_numpy(float), p[f"tgt_{h}m"].to_numpy(float)
    for tr_d, va_d in purged_walk_forward(len(dates), horizon=h, n_folds=5, min_train=60, embargo=1):
        tr, va = np.isin(pos, tr_d), np.isin(pos, va_d)
        pred[va] = models.train_and_predict_regression(kind, x[tr], y[tr], x[va], seed=SPEC.seed)[0]
    p["pred"] = pred
    return p.dropna(subset=["pred"]).set_index(["date", "symbol"])["pred"]


def weights_from_scores(scores: pd.Series, closes: pd.DataFrame) -> pd.DataFrame:
    vol = P.ewma_vol(P.returns(closes))
    wide = scores.unstack("symbol").reindex(columns=closes.columns)
    me = pd.DatetimeIndex(wide.index)
    w = wide.clip(-2, 2) * P.TARGET / vol.reindex(me)
    return P.hold_monthly(w, closes.index)


def ic(scores: pd.Series, panel: pd.DataFrame, h: int) -> float:
    t = panel.set_index(["date", "symbol"])[f"tgt_{h}m"].reindex(scores.index)
    j = pd.DataFrame({"s": scores, "t": t}).dropna().reset_index()
    vals = [g["s"].rank().corr(g["t"].rank()) for _, g in j.groupby("date") if len(g) >= 5]
    return float(np.nanmean(vals)) if vals else float("nan")


def main() -> int:
    import trend_lane_artifacts as T

    closes = T.closes()
    panel = pd.read_parquet(REPO / ".cache/trend_panel.parquet")
    panel["date"] = pd.to_datetime(panel["date"])
    a1, _, _ = P.portfolio(P.tsmom(closes, 12), closes)
    a2, _, _ = P.portfolio(P.macd_trend(closes), closes)
    res = []
    for tid, kind, h in TRIALS:
        sc = oof_scores(panel, kind, h)
        cand, _, turn = P.portfolio(weights_from_scores(sc, closes), closes)
        first = pd.Timestamp(sc.index.get_level_values("date").min())
        cand = cand[cand.index > first]
        j = pd.concat([cand, a1, a2], axis=1, join="inner").dropna()
        j.columns = ["cand", "a1", "a2"]
        r = R.score_returns_diff(tid, j["cand"].to_numpy(), j["a1"].to_numpy(), j.index.to_numpy(), SPEC)
        r.update(
            model=kind,
            horizon_months=h,
            oos_start=str(j.index.min().date()),
            oos_end=str(j.index.max().date()),
            candidate=P.stats(j["cand"]),
            a1=P.stats(j["a1"]),
            a2=P.stats(j["a2"]),
            # turnover is a pandas Series from w.fillna(0) in premia.portfolio: finite
            turnover_daily=float(turn[turn.index > first].mean()),  # healer: ignore
            ic_mean=ic(sc, panel, h),
        )
        res.append(r)
    R.finalize(
        res, ledger=REPO / trial_ledger.DEFAULT_LEDGER, sources={"panel": "trend_panel.parquet", "round": "trend-lane"}
    )
    (REPO / ".cache/quant-trend-lane.json").write_text(
        json.dumps(res, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    )
    for r in res:
        print(
            r["trial"],
            r["model"],
            r["horizon_months"],
            round(r["candidate"]["sharpe_ann"], 3),
            round(r["a1"]["sharpe_ann"], 3),
            round(r["a2"]["sharpe_ann"], 3),
            round(r["ic_mean"], 4),
            round(r["turnover_daily"], 3),
            r["p"],
            r["p_holm"],
            r["dsr"],
            r["verdict"],
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
