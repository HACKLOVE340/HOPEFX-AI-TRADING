#!/usr/bin/env python3
"""Leakage-safe feature-family and target/horizon ablation study.

Every scenario is defined before OOS evaluation. Scenarios are ranked by purged
chronological CV; OOS is frozen to the final two calendar years and is never
used to select a configuration. The report is diagnostic and cannot promote a
model by itself.
"""

from __future__ import annotations

import os
import tempfile
import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml.oos_skill import oos_skill_metrics
from ml.train_advanced import fetch_gold_ohlcv, fetch_macro

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ablate_horizon5")


def family_columns(columns: list[str], family: str) -> list[str]:
    prefix = {
        "calendar": ("cal_",),
        "macro": ("macro_",),
        "institutional": ("inst_", "of_", "cot_", "obv_", "amihud", "volume_"),
        "interaction": ("ri_", "im_", "regime_", "mtf_"),
        "volatility": ("vol_", "rvol_", "parkinson", "garch", "hl_spread", "ri_bb", "bb_"),
        "price_action": (
            "pa_",
            "mom_",
            "breakout",
            "dist_",
            "near_",
            "efficiency",
            "adx",
            "cci_",
            "di_",
            "minus_di",
            "plus_di",
            "williams",
            "stoch_",
            "hurst",
            "frac_",
            "zscore_",
        ),
    }
    if family == "all":
        return list(columns)
    prefixes = prefix[family]
    selected = [c for c in columns if c.startswith(prefixes) or any(c == p for p in prefixes)]
    # Some families use exact prefixes that also need substring matching.
    if family == "volatility":
        selected = [c for c in columns if c.startswith(prefixes) or "vol" in c or "atr" in c]
    if family == "institutional":
        selected = [c for c in columns if c.startswith(prefixes) or c == "amihud" or "volume" in c]
    return sorted(set(selected))


def model(params: dict[str, Any]):
    import xgboost as xgb
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    return Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "model",
                xgb.XGBClassifier(
                    **params,
                    objective="binary:logistic",
                    eval_metric="logloss",
                    random_state=42,
                    n_jobs=1,
                ),
            ),
        ]
    )


def purged_cv(X: pd.DataFrame, y: pd.Series, *, horizon: int, splits: int, params: dict[str, Any]) -> dict[str, Any]:
    from sklearn.metrics import accuracy_score, balanced_accuracy_score, roc_auc_score
    from sklearn.model_selection import TimeSeriesSplit

    rows = []
    for fold, (train_idx, test_idx) in enumerate(TimeSeriesSplit(n_splits=splits, gap=horizon).split(X), start=1):
        yt = y.iloc[train_idx]
        yv = y.iloc[test_idx]
        if yt.nunique() < 2 or yv.nunique() < 2:
            continue
        m = model(params)
        m.fit(X.iloc[train_idx], yt)
        p = m.predict_proba(X.iloc[test_idx])[:, 1]
        pred = (p >= 0.5).astype(int)
        acc = float(accuracy_score(yv, pred))
        majority = max(float(yv.mean()), float(1 - yv.mean()))
        rows.append(
            {
                "fold": fold,
                "accuracy": acc,
                "majority_baseline": majority,
                "skill_delta": acc - majority,
                "balanced_accuracy": float(balanced_accuracy_score(yv, pred)),
                "auc": float(roc_auc_score(yv, p)),
            }
        )
    if not rows:
        return {"valid_folds": 0}
    frame = pd.DataFrame(rows)
    return {
        "valid_folds": len(rows),
        "mean_accuracy": float(frame.accuracy.mean()),
        "mean_majority_baseline": float(frame.majority_baseline.mean()),
        "mean_skill_delta": float(frame.skill_delta.mean()),
        "mean_balanced_accuracy": float(frame.balanced_accuracy.mean()),
        "mean_auc": float(frame.auc.mean()),
        # NaN-safe: sum over a boolean comparison, not over a float column.
        "folds_beating_majority": int((frame.skill_delta > 0).sum()),  # healer: ignore (nan_leak)
        "folds": rows,
    }


def common_oos_split(
    X: pd.DataFrame,
    y: pd.Series,
    *,
    start: pd.Timestamp,
    end: pd.Timestamp,
    horizon: int,
) -> dict[str, Any]:
    """Use one exact calendar OOS interval for every scenario."""
    oos_mask = (X.index >= start) & (X.index <= end)
    X_oos, y_oos = X.loc[oos_mask], y.loc[oos_mask]
    X_cv, y_cv = X.loc[X.index < start], y.loc[X.index < start]
    if len(X_cv) <= horizon or len(X_oos) < 100:
        raise RuntimeError(f"common OOS split too small: cv={len(X_cv)}, oos={len(X_oos)}, horizon={horizon}")
    X_cv, y_cv = X_cv.iloc[:-horizon], y_cv.iloc[:-horizon]
    return {
        "X_cv": X_cv,
        "y_cv": y_cv,
        "X_oos": X_oos,
        "y_oos": y_oos,
        "oos_start": start.date().isoformat(),
        "oos_end": end.date().isoformat(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", type=int, default=6)
    parser.add_argument("--oos-years", type=float, default=2.0)
    parser.add_argument("--splits", type=int, default=4)
    parser.add_argument("--cached-csv", default="data/XAUUSD_40Y.csv")
    parser.add_argument("--output-dir", default=os.path.join(tempfile.gettempdir(), "arena-ablation-20261105"))
    args = parser.parse_args()

    from ml.features_extended import build_extended_features

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    ohlcv = fetch_gold_ohlcv("XAUUSD", args.years, use_cached=True, cached_csv=args.cached_csv, allow_download=False)
    macro = fetch_macro(ohlcv.index[0].to_pydatetime(), ohlcv.index[-1].to_pydatetime())
    common_end = pd.Timestamp(ohlcv.index[-1]).normalize()
    common_start = common_end - pd.DateOffset(years=int(args.oos_years))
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
    }
    families = ["all", "price_action", "volatility", "calendar", "macro", "institutional", "interaction"]
    results: list[dict[str, Any]] = []
    scenario_id = 0
    for horizon in (1, 3, 5, 10):
        for filtered in (True, False):
            X, y = build_extended_features(
                ohlcv,
                macro_df=macro,
                horizon=horizon,
                use_filtered_target=filtered,
                min_move_atr=0.25,
            )
            split = common_oos_split(X, y, start=common_start, end=common_end, horizon=horizon)
            X_cv, y_cv = split["X_cv"], split["y_cv"]
            X_oos, y_oos = split["X_oos"], split["y_oos"]
            for family in families:
                scenario_id += 1
                cols = family_columns(list(X.columns), family)
                if not cols:
                    raise RuntimeError(f"Feature family {family} resolved to zero columns")
                cv = purged_cv(X_cv[cols], y_cv, horizon=horizon, splits=args.splits, params=params)
                m = model(params)
                m.fit(X_cv[cols], y_cv)
                proba = m.predict_proba(X_oos[cols])[:, 1]
                preds = (proba >= 0.5).astype(int)
                oos = oos_skill_metrics(y_oos.to_numpy(), proba, preds=preds, block_len=horizon)
                record = {
                    "scenario_id": scenario_id,
                    "horizon": horizon,
                    "filtered_target": filtered,
                    "feature_family": family,
                    "feature_count": len(cols),
                    "features": cols,
                    "oos_period": {"start": split["oos_start"], "end": split["oos_end"]},
                    "cv": cv,
                    "oos": oos,
                }
                results.append(record)
                log.info(
                    "%02d h=%d filtered=%s family=%s features=%d CVskill=%+.4f OOS=%.4f base=%.4f AUC=%.4f",
                    scenario_id,
                    horizon,
                    filtered,
                    family,
                    len(cols),
                    cv.get("mean_skill_delta", float("nan")),
                    oos.get("oos_accuracy", float("nan")),
                    oos.get("oos_majority_baseline_accuracy", float("nan")),
                    oos.get("oos_auc", float("nan")),
                )
    valid = [r for r in results if r["cv"].get("valid_folds", 0) == args.splits]
    valid.sort(key=lambda r: (r["cv"].get("mean_skill_delta", -1), r["cv"].get("mean_auc", -1)), reverse=True)
    for rank, record in enumerate(valid, start=1):
        record["cv_rank"] = rank
        record["cv_selected_global"] = rank == 1
    summary = {
        "schema_version": 1,
        "status": "evaluated_not_promoted",
        "protocol": "56 pre-specified scenarios; purged chronological CV ranking; common 2-year OOS diagnostic window",
        "scenario_count": len(results),
        "horizons": [1, 3, 5, 10],
        "target_modes": ["filtered", "unfiltered"],
        "feature_families": families,
        "global_cv_winner": valid[0] if valid else None,
        "promotion_rule": "strictly beat same-window majority baseline and have moving-block AUC lower bound > 0.5; operational gates remain separate",
    }
    (out / "ablation_results.json").write_text(json.dumps(results, indent=2) + "\n")
    (out / "ablation_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    log.info("Ablation artifacts written to %s", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
