#!/usr/bin/env python3
"""Analyze the horizon-10 unfiltered volatility diagnostic without reusing it for promotion.

This script measures the already-used diagnostic OOS by calendar sub-period and
feature importance, then checks whether a genuinely new post-OOS forward
holdout exists. It refuses to fabricate one when the data ends at the prior
OOS boundary or contains future-dated rows.
"""

from __future__ import annotations

import os
import tempfile
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml.oos_skill import oos_skill_metrics
from ml.train_advanced import fetch_gold_ohlcv, fetch_macro

VOLATILITY_COLUMNS = [
    "garch_proxy",
    "hl_spread",
    "inst_poc_dist_atr",
    "inst_vah_dist_atr",
    "inst_val_dist_atr",
    "of_buy_vol",
    "of_sell_vol",
    "of_vol_surge",
    "of_vol_surge_flag",
    "parkinson_vol",
    "regime_vol",
    "regime_vol_regime",
    "ri_bb_expansion",
    "ri_bb_pct",
    "ri_bb_squeeze",
    "ri_bb_width",
    "ri_bb_width_z20",
    "ri_trend_vol_confirm",
    "ri_vol_adj_mom",
    "rvol_10",
    "rvol_20",
    "rvol_5",
    "rvol_60",
    "vol_of_vol",
    "vol_ratio_10_60",
    "vol_ratio_5_20",
    "vol_regime",
    "volume_z20",
]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cached-csv", default="data/XAUUSD_40Y.csv")
    parser.add_argument("--output-dir", default=os.path.join(tempfile.gettempdir(), "arena-h10-volatility-analysis"))
    parser.add_argument("--oos-start", default="2024-10-30")
    parser.add_argument("--oos-end", default="2026-10-30")
    args = parser.parse_args()

    from ml.features_extended import build_extended_features
    from sklearn.metrics import accuracy_score, roc_auc_score
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler
    import xgboost as xgb

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    ohlcv = fetch_gold_ohlcv("XAUUSD", 6, use_cached=True, cached_csv=args.cached_csv, allow_download=False)
    data_end = pd.Timestamp(ohlcv.index[-1]).date()
    oos_start = pd.Timestamp(args.oos_start).date()
    oos_end = pd.Timestamp(args.oos_end).date()
    today = datetime.now(timezone.utc).date()

    # A new forward holdout must begin strictly after the prior OOS end and
    # must contain enough mature horizon-10 labels. Future-dated bars are not
    # accepted as evidence.
    valid_future_rows = ohlcv.index.date > oos_end
    future_count = int(valid_future_rows.sum())
    future_dates = [str(x.date()) for x in ohlcv.index[valid_future_rows][:20]]
    forward = {
        "status": "ready" if future_count >= 10 else "blocked",
        "reason": None
        if future_count >= 10
        else "no valid post-OOS bars are available; wait for a fresh approved export",
        "prior_oos_end": str(oos_end),
        "dataset_last_bar": str(data_end),
        "today_utc": str(today),
        "post_oos_rows": future_count,
        "post_oos_sample_dates": future_dates,
        "future_dated_rows_present": bool((ohlcv.index.date > today).any()),
    }
    if forward["future_dated_rows_present"]:
        forward["status"] = "blocked"
        forward["reason"] = "dataset contains future-dated rows; refusing to use them as a holdout"

    macro = fetch_macro(ohlcv.index[0].to_pydatetime(), ohlcv.index[-1].to_pydatetime())
    X, y = build_extended_features(
        ohlcv,
        macro_df=macro,
        horizon=10,
        use_filtered_target=False,
        min_move_atr=0.25,
    )
    # Reproduce scenario 52's common OOS boundary exactly.
    X_cv, y_cv = X.loc[X.index < pd.Timestamp(oos_start)], y.loc[X.index < pd.Timestamp(oos_start)]
    X_oos, y_oos = (
        X.loc[(X.index >= pd.Timestamp(oos_start)) & (X.index <= pd.Timestamp(oos_end))],
        y.loc[(y.index >= pd.Timestamp(oos_start)) & (y.index <= pd.Timestamp(oos_end))],
    )
    X_cv, y_cv = X_cv.iloc[:-10], y_cv.iloc[:-10]
    params = {
        "n_estimators": 500,
        "max_depth": 3,
        "learning_rate": 0.03,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "min_child_weight": 3,
        "gamma": 0.05,
        "reg_alpha": 0.1,
        "reg_lambda": 1.5,
        "scale_pos_weight": 1.0,
        "objective": "binary:logistic",
        "eval_metric": "logloss",
        "random_state": 42,
        "n_jobs": 1,
    }
    model = Pipeline([("scaler", StandardScaler()), ("model", xgb.XGBClassifier(**params))])
    model.fit(X_cv[VOLATILITY_COLUMNS], y_cv)
    proba = model.predict_proba(X_oos[VOLATILITY_COLUMNS])[:, 1]
    preds = (proba >= 0.5).astype(int)
    overall = oos_skill_metrics(y_oos.to_numpy(), proba, preds=preds, block_len=10)

    regime_rows = []
    periods = pd.Series(X_oos.index.date, index=X_oos.index).groupby(pd.Grouper(freq="6ME"))
    for period, idx_dates in periods:
        idx = idx_dates.index
        if len(idx) < 30:
            continue
        actual = y_oos.loc[idx].to_numpy()
        scores = proba[X_oos.index.get_indexer(idx)]
        hard = (scores >= 0.5).astype(int)
        row = {
            "period_end": str(period.date()),
            "n": int(len(idx)),
            "label_up_rate": float(actual.mean()),
            "predicted_up_rate": float(hard.mean()),
            "accuracy": float(accuracy_score(actual, hard)),
        }
        row["majority_baseline"] = max(row["label_up_rate"], 1 - row["label_up_rate"])
        row["skill_delta"] = row["accuracy"] - row["majority_baseline"]
        row["auc"] = float(roc_auc_score(actual, scores)) if len(np.unique(actual)) == 2 else None
        regime_rows.append(row)

    booster = model.named_steps["model"]
    importances = dict(zip(VOLATILITY_COLUMNS, booster.feature_importances_, strict=False))
    top_features = [
        {"feature": k, "importance": float(v)}
        for k, v in sorted(importances.items(), key=lambda kv: kv[1], reverse=True)
    ]
    report = {
        "schema_version": 1,
        "diagnostic_scenario": {
            "horizon": 10,
            "filtered_target": False,
            "feature_family": "volatility",
            "feature_count": len(VOLATILITY_COLUMNS),
            "prior_oos_start": str(oos_start),
            "prior_oos_end": str(oos_end),
        },
        "overall_reproduction": overall,
        "regime_subperiods": regime_rows,
        "top_feature_importances": top_features,
        "forward_holdout": forward,
        "interpretation": [
            "The 0.598 AUC is a ranking result on the already-used OOS window, not a new forward validation.",
            "Accuracy remains below the same-window majority baseline, with a flagged negative prior shift.",
            "A new forward holdout is blocked until an approved export adds bars strictly after the prior OOS end.",
        ],
    }
    (out / "h10_volatility_analysis.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0 if forward["status"] == "ready" else 2


if __name__ == "__main__":
    raise SystemExit(main())
