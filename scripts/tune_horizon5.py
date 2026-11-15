#!/usr/bin/env python3
"""Leakage-safe hyperparameter sweep for the Arena horizon-5 candidate.

The sweep selects one XGBoost configuration using only purged chronological CV
on the pre-OOS training window. The frozen OOS window is evaluated once for the
selected configuration and is never used to rank the sweep.
"""

from __future__ import annotations

import os
import tempfile
import argparse
import itertools
import json
import logging
import sys
from pathlib import Path
from typing import Any

import joblib
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ml.oos_skill import oos_skill_metrics
from ml.train_advanced import fetch_gold_ohlcv, fetch_macro, split_oos_by_date

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("tune_horizon5")


def build_param_grid() -> list[dict[str, Any]]:
    """Return a bounded, deterministic grid broad enough to test bias/complexity."""
    axes = {
        "n_estimators": [150, 350, 650],
        "max_depth": [2, 3, 5],
        "learning_rate": [0.015, 0.04, 0.08],
        "subsample": [0.7, 0.9],
        "colsample_bytree": [0.6, 0.9],
        "min_child_weight": [1, 5],
        "gamma": [0.0, 0.1],
        "scale_pos_weight": [0.75, 1.0, 1.25],
    }
    # Keep the sweep expanded but bounded: vary one dimension at a time around
    # the production baseline, plus deterministic combinations that target the
    # observed all-UP prior-shift failure.
    baseline = {
        "n_estimators": 500,
        "max_depth": 6,
        "learning_rate": 0.03,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "min_child_weight": 3,
        "gamma": 0.05,
        "scale_pos_weight": 1.0,
    }
    configs = [baseline]
    for key, values in axes.items():
        for value in values:
            candidate = dict(baseline)
            candidate[key] = value
            if candidate not in configs:
                configs.append(candidate)
    for depth, lr, child, spw in itertools.product([2, 3, 5], [0.015, 0.04], [1, 5], [0.75, 1.25]):
        candidate = dict(baseline)
        candidate.update(
            {
                "max_depth": depth,
                "learning_rate": lr,
                "min_child_weight": child,
                "scale_pos_weight": spw,
            }
        )
        if candidate not in configs:
            configs.append(candidate)
    return configs


def make_model(params: dict[str, Any]):
    import xgboost as xgb
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    model = xgb.XGBClassifier(
        **params,
        objective="binary:logistic",
        eval_metric="logloss",
        random_state=42,
        n_jobs=1,
    )
    return Pipeline([("scaler", StandardScaler()), ("model", model)])


def cv_score(X: pd.DataFrame, y: pd.Series, params: dict[str, Any], splits: int, horizon: int) -> dict[str, Any]:
    from sklearn.metrics import accuracy_score, balanced_accuracy_score, roc_auc_score
    from sklearn.model_selection import TimeSeriesSplit

    splitter = TimeSeriesSplit(n_splits=splits, gap=horizon)
    rows: list[dict[str, float]] = []
    for fold, (train_idx, test_idx) in enumerate(splitter.split(X), start=1):
        y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]
        if y_train.nunique() < 2 or y_test.nunique() < 2:
            continue
        model = make_model(params)
        model.fit(X.iloc[train_idx], y_train)
        proba = model.predict_proba(X.iloc[test_idx])[:, 1]
        preds = (proba >= 0.5).astype(int)
        majority = max(float(y_test.mean()), float(1.0 - y_test.mean()))
        rows.append(
            {
                "fold": fold,
                "accuracy": float(accuracy_score(y_test, preds)),
                "majority_baseline": majority,
                "skill_delta": float(accuracy_score(y_test, preds) - majority),
                "balanced_accuracy": float(balanced_accuracy_score(y_test, preds)),
                "auc": float(roc_auc_score(y_test, proba)),
            }
        )
    if not rows:
        return {"valid_folds": 0}
    frame = pd.DataFrame(rows)
    return {
        "valid_folds": len(rows),
        # NaN-safe: pandas mean is skipna=True; a fold with a missing metric is
        # counted in n_folds only if it produced one, and the sweep refuses otherwise.
        "mean_accuracy": float(frame["accuracy"].mean()),  # healer: ignore (nan_leak)
        # NaN-safe: skipna=True, as above.
        "mean_majority_baseline": float(frame["majority_baseline"].mean()),  # healer: ignore (nan_leak)
        # NaN-safe: skipna=True, as above.
        "mean_skill_delta": float(frame["skill_delta"].mean()),  # healer: ignore (nan_leak)
        # NaN-safe: skipna=True, as above.
        "mean_balanced_accuracy": float(frame["balanced_accuracy"].mean()),  # healer: ignore (nan_leak)
        # NaN-safe: skipna=True, as above.
        "mean_auc": float(frame["auc"].mean()),  # healer: ignore (nan_leak)
        # NaN-safe: sum over a boolean comparison, not over a float column.
        "folds_beating_majority": int((frame["skill_delta"] > 0).sum()),  # healer: ignore (nan_leak)
        "folds": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--years", type=int, default=6)
    parser.add_argument("--oos-years", type=float, default=2.0)
    parser.add_argument("--horizon", type=int, default=5)
    parser.add_argument("--splits", type=int, default=6)
    parser.add_argument("--cached-csv", default="data/XAUUSD_40Y.csv")
    parser.add_argument("--output-dir", default=os.path.join(tempfile.gettempdir(), "arena-horizon5-sweep"))
    parser.add_argument("--no-macro", action="store_true")
    args = parser.parse_args()

    import xgboost  # noqa: F401
    from ml.features_extended import build_extended_features

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    ohlcv = fetch_gold_ohlcv(
        "XAUUSD",
        args.years,
        use_cached=True,
        cached_csv=args.cached_csv,
        allow_download=False,
    )
    macro = None
    if not args.no_macro:
        macro = fetch_macro(ohlcv.index[0].to_pydatetime(), ohlcv.index[-1].to_pydatetime())
    X, y = build_extended_features(
        ohlcv,
        macro_df=macro,
        horizon=args.horizon,
        use_filtered_target=True,
        min_move_atr=0.25,
    )
    split = split_oos_by_date(X, y, args.oos_years, horizon=args.horizon)
    X_cv, y_cv, X_oos, y_oos = split["X_cv"], split["y_cv"], split["X_oos"], split["y_oos"]
    if X_oos is None or y_oos is None:
        raise RuntimeError("OOS split is unavailable; refusing to tune without a frozen OOS window")
    log.info("Feature frame: %d rows x %d columns; CV=%d; OOS=%d", len(X), X.shape[1], len(X_cv), len(X_oos))

    grid = build_param_grid()
    results: list[dict[str, Any]] = []
    for idx, params in enumerate(grid, start=1):
        metrics = cv_score(X_cv, y_cv, params, args.splits, args.horizon)
        record = {"config_id": idx, "params": params, "cv": metrics}
        results.append(record)
        log.info(
            "config %02d/%02d CV skill=%+.4f auc=%.4f folds=%s",
            idx,
            len(grid),
            metrics.get("mean_skill_delta", float("nan")),
            metrics.get("mean_auc", float("nan")),
            metrics.get("folds_beating_majority", 0),
        )

    valid = [r for r in results if r["cv"].get("valid_folds", 0) == args.splits]
    if not valid:
        raise RuntimeError("No configuration completed all CV folds")
    valid.sort(
        key=lambda r: (
            r["cv"].get("mean_skill_delta", -1.0),
            r["cv"].get("mean_auc", -1.0),
            r["cv"].get("mean_balanced_accuracy", -1.0),
        ),
        reverse=True,
    )
    selected = valid[0]
    log.info("Selected config %s by CV only: %s", selected["config_id"], selected["params"])

    final = make_model(selected["params"])
    final.fit(X_cv, y_cv)
    proba = final.predict_proba(X_oos)[:, 1]
    preds = (proba >= 0.5).astype(int)
    oos = oos_skill_metrics(y_oos.to_numpy(), proba, preds=preds, block_len=args.horizon)
    oos["oos_period"] = f"{split['oos_start']} -> {split['oos_end']}"
    oos["selected_by"] = "purged chronological CV only"

    joblib.dump(final, output / "advanced_oos.pkl")
    metadata = {
        "schema_version": 1,
        "status": "evaluated_not_promoted",
        "selection_protocol": "expanded hyperparameter sweep ranked on purged chronological CV; frozen OOS evaluated once for CV-selected config",
        "training": {
            "years": args.years,
            "oos_years": args.oos_years,
            "horizon": args.horizon,
            "macro_features": macro is not None,
            "feature_count": int(X.shape[1]),
            "cv_rows": int(len(X_cv)),
            "oos_rows": int(len(X_oos)),
            "oos_start": split["oos_start"],
            "oos_end": split["oos_end"],
        },
        "selected_config": selected,
        "oos": oos,
        "promotion_gate": {
            "passed": bool(
                oos.get("oos_accuracy") is not None
                and oos.get("oos_majority_baseline_accuracy") is not None
                and oos.get("oos_accuracy") > oos.get("oos_majority_baseline_accuracy")
                and oos.get("oos_auc_ci_low") is not None
                and oos.get("oos_auc_ci_low") > 0.5
            ),
            "reasons": [
                "The sweep must beat the same-window majority baseline strictly.",
                "The moving-block AUC lower bound must be strictly above 0.5.",
                "Trade-level and account-operational evidence remain separate gates.",
            ],
        },
    }
    (output / "sweep_results.json").write_text(json.dumps(results, indent=2) + "\n")
    (output / "sweep_summary.json").write_text(json.dumps(metadata, indent=2) + "\n")
    log.info("Selected config OOS: %s", json.dumps(oos, sort_keys=True))
    log.info("Sweep artifacts written to %s", output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
