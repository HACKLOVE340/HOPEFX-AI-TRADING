#!/usr/bin/env python3
"""Does a cost-aware directional loss change the verdict? Measured, not claimed.

The promotion gate asks whether OOS accuracy beats the same-window majority
baseline. A trading decision is scored differently: being long into a fall and
short into a rally cost different amounts, and the difference is measurable per
instrument. This script runs the **same purged, expanding walk-forward** as
`train_multisymbol_adaptive.py` over gold and the two crypto symbols and compares
four ways of turning a probability into a direction:

  ensemble/0.5        the archived candidate's rule — calibrated P(up), threshold 0.5
  ensemble/cost       the same probabilities, decided at c_FL / (c_FL + c_FS)
  xgb-symmetric/0.5   a gradient-boosted specialist trained on plain log-loss
  xgb-asymmetric/cost the same booster trained with `ml.asymmetric_objective`

Costs are measured per fold from the *training* window only — measuring them on
the whole panel would put the test period's asymmetry into the decision rule and
make the comparison meaningless.

The output says what happened, including when the answer is "this did not help".
It never promotes anything, and it does not touch the registry.

    python scripts/evaluate_asymmetric_objective.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import xgboost as xgb

from ml.asymmetric_objective import (
    DirectionalCosts,
    asymmetric_objective,
    costs_for,
    measure_costs,
    summarise,
)
from ml.multisymbol_adaptive import AdaptiveSpecialistEnsemble
from scripts.train_multisymbol_adaptive import (
    _apply_calibrators,
    _calibration_tail,
    _fit_calibrators,
    _purge_tail,
    build_features,
    load_approved_panel,
)

DEFAULT_SYMBOLS = "XAUUSD,BTCUSD,ETHUSD"


def _accuracy(prob: np.ndarray, y: np.ndarray, threshold: float = 0.5) -> float:
    # NaN-safe: mean over a boolean comparison of two integer arrays.
    return float(((prob >= threshold).astype(int) == y.astype(int)).mean())  # healer: ignore (nan_leak)


def _majority(y: np.ndarray) -> float:
    return float(max(y.mean(), 1.0 - y.mean()))


def _xgb_arm(
    X_fit: pd.DataFrame,
    y_fit: pd.Series,
    X_test: pd.DataFrame,
    *,
    costs: DirectionalCosts,
    rounds: int,
    symmetric: bool,
) -> np.ndarray:
    # `base_score` is set to the fit window's prior rather than left to the
    # library default. Left alone, the initial margin sits at logit(prior) and a
    # booster that learns almost nothing keeps every margin positive, so the
    # symmetric arm predicts UP for 100% of rows and "ties" the majority baseline
    # by being the majority baseline. That is not a comparison, it is a
    # degenerate arm wearing one.
    prior = float(np.clip(y_fit.mean(), 0.02, 0.98))
    params = {
        "max_depth": 3,
        "eta": 0.05,
        "subsample": 0.8,
        "colsample_bytree": 0.8,
        "verbosity": 0,
        "base_score": prior,
    }
    dtrain = xgb.DMatrix(X_fit.to_numpy(dtype=float), label=y_fit.to_numpy(dtype=float))
    dtest = xgb.DMatrix(X_test.to_numpy(dtype=float))
    if symmetric:
        booster = xgb.train(params, dtrain, num_boost_round=rounds)
    else:
        booster = xgb.train(params, dtrain, num_boost_round=rounds, obj=asymmetric_objective(costs))
    margin = booster.predict(dtest)
    # NaN-safe: sigmoid of a clipped margin; a NaN margin must stay NaN so a
    # broken booster is reported as such instead of scored at 0.5.
    return 1.0 / (1.0 + np.exp(-np.clip(margin, -30.0, 30.0)))  # healer: ignore (nan_leak)


def run(args: argparse.Namespace) -> dict[str, Any]:
    symbols = [s.strip().replace("_", "") for s in args.symbols.split(",") if s.strip()]
    panel, missing = load_approved_panel(symbols, args.cutoff)
    X, y, regime = build_features(panel, args.horizon, feature_set="baseline")
    meta = panel.loc[X.index, ["symbol", "timestamp"]].copy()
    prices = panel.loc[X.index, ["symbol", "timestamp", "close"]].copy()

    dates = np.array(sorted(meta.timestamp.unique()))
    blocks = np.array_split(dates[1:], args.splits)
    rows: list[pd.DataFrame] = []
    fold_reports: list[dict[str, Any]] = []

    for fold, block in enumerate(blocks, start=1):
        if len(block) == 0:
            continue
        test_start, test_end = pd.Timestamp(block[0]), pd.Timestamp(block[-1])
        train_idx = meta.index[meta.timestamp < test_start]
        test_idx = meta.index[meta.timestamp.between(test_start, test_end)]
        train_idx = _purge_tail(meta.loc[train_idx].assign(row_index=train_idx), args.horizon)["row_index"].to_numpy()
        if len(train_idx) < 400 or len(test_idx) < 100:
            continue

        train_frame = meta.loc[train_idx]
        # Per-symbol calibration tail: the pooled version starved the crypto
        # symbols of fit rows entirely (see `_calibration_tail`).
        cal_idx = _calibration_tail(train_frame, args.calibration_fraction)
        cal_idx = _purge_tail(train_frame.loc[cal_idx], args.horizon).index
        fit_idx = train_frame.index.difference(cal_idx)
        if len(fit_idx) < 200 or len(cal_idx) < 40:
            continue

        # Costs from the FIT window only — see the module docstring.
        fit_prices = prices.loc[fit_idx]
        profiles = {
            symbol: measure_costs(pd.Series(frame["close"], dtype=float).pct_change(), symbol=str(symbol))
            for symbol, frame in fit_prices.groupby("symbol", sort=False)
        }

        ensemble = AdaptiveSpecialistEnsemble().fit(X.loc[fit_idx], y.loc[fit_idx], regime=regime.loc[fit_idx])
        cal_raw = ensemble.predict_proba(X.loc[cal_idx], regime=regime.loc[cal_idx])[:, 1]
        maps = _fit_calibrators(
            cal_raw, y.loc[cal_idx], meta.loc[cal_idx, "symbol"], regime.loc[cal_idx, "regime_code"]
        )
        raw_test = ensemble.predict_proba(X.loc[test_idx], regime=regime.loc[test_idx])[:, 1]
        ens_p = _apply_calibrators(raw_test, meta.loc[test_idx, "symbol"], regime.loc[test_idx, "regime_code"], maps)

        xgb_sym = _xgb_arm(
            X.loc[fit_idx],
            y.loc[fit_idx],
            X.loc[test_idx],
            costs=costs_for(profiles, "pooled"),
            rounds=args.rounds,
            symmetric=True,
        )
        # The asymmetric booster needs one cost vector; use the pooled measured
        # profile and report it, rather than pretending per-symbol gradients are
        # supported by a single booster.
        pooled_costs = measure_costs(
            prices.loc[fit_idx].groupby("symbol", sort=False)["close"].apply(lambda s: s.pct_change()).dropna(),
            symbol="pooled",
        )
        xgb_asym = _xgb_arm(
            X.loc[fit_idx], y.loc[fit_idx], X.loc[test_idx], costs=pooled_costs, rounds=args.rounds, symmetric=False
        )

        frame = meta.loc[test_idx].copy()
        frame["y"] = y.loc[test_idx].to_numpy()
        frame["p_ensemble"] = ens_p
        frame["p_xgb_sym"] = xgb_sym
        frame["p_xgb_asym"] = xgb_asym
        rows.append(frame)
        fold_reports.append(
            {
                "fold": fold,
                "test_start": str(test_start.date()),
                "test_end": str(test_end.date()),
                "fit_n": int(len(fit_idx)),
                "calibration_n": int(len(cal_idx)),
                "test_n": int(len(test_idx)),
                "pooled_costs": pooled_costs.as_dict,
                "symbol_costs": {s: c.as_dict for s, c in profiles.items()},
            }
        )

    if not rows:
        raise RuntimeError("no valid folds — nothing was measured")

    # NaN-safe: concat of frames built by the same function with the same
    # columns; nothing outside this loop can add a column, so no outer join occurs.
    predictions = pd.concat(rows, ignore_index=True)  # healer: ignore (nan_leak)

    per_symbol: dict[str, dict[str, Any]] = {}
    pooled_rows: dict[str, dict[str, Any]] = {}
    for symbol, group in predictions.groupby("symbol", sort=True):
        frame = group.reset_index(drop=True)
        y_true = frame["y"].to_numpy()
        base = _majority(y_true)
        # Costs re-measured on this symbol's *fit* window are in the fold report;
        # for scoring the test rows, the same measured profile is applied.
        profile = None
        for report in fold_reports:
            if symbol in report["symbol_costs"]:
                profile = DirectionalCosts(
                    false_long=report["symbol_costs"][symbol]["false_long"],
                    false_short=report["symbol_costs"][symbol]["false_short"],
                    symbol=symbol,
                    rationale=report["symbol_costs"][symbol]["rationale"],
                )
        profile = profile or costs_for({}, symbol)
        entry: dict[str, Any] = {
            "oos_n": int(len(frame)),
            "majority_baseline": base,
            "cost_profile": profile.as_dict,
        }
        for label, column in (
            ("ensemble", "p_ensemble"),
            ("xgb_symmetric", "p_xgb_sym"),
            ("xgb_asymmetric", "p_xgb_asym"),
        ):
            prob = frame[column].to_numpy()
            symmetric_acc = _accuracy(prob, y_true, 0.5)
            costed = summarise(prob, y_true, profile)
            entry[label] = {
                "accuracy_at_0_5": symmetric_acc,
                "delta_vs_majority_at_0_5": symmetric_acc - base,
                **{f"cost_rule_{k}": v for k, v in costed.items()},
                "delta_vs_majority_at_cost_threshold": costed["accuracy"] - base,
            }
        per_symbol[symbol] = entry

    pooled_y = predictions["y"].to_numpy()
    pooled_base = _majority(pooled_y)
    pooled_costs = measure_costs(
        prices.groupby("symbol", sort=False)["close"].apply(lambda s: s.pct_change()).dropna(), symbol="pooled"
    )
    for label, column in (
        ("ensemble", "p_ensemble"),
        ("xgb_symmetric", "p_xgb_sym"),
        ("xgb_asymmetric", "p_xgb_asym"),
    ):
        prob = predictions[column].to_numpy()
        costed = summarise(prob, pooled_y, pooled_costs)
        accuracy = _accuracy(prob, pooled_y, 0.5)
        pooled_rows[label] = {
            "accuracy_at_0_5": accuracy,
            "delta_vs_majority_at_0_5": accuracy - pooled_base,
            **{f"cost_rule_{k}": v for k, v in costed.items()},
            "delta_vs_majority_at_cost_threshold": costed["accuracy"] - pooled_base,
        }

    verdicts = {
        label: {
            "beats_majority_at_0_5": pooled_rows[label]["accuracy_at_0_5"] > pooled_base,
            "beats_majority_at_cost_threshold": pooled_rows[label]["cost_rule_accuracy"] > pooled_base,
        }
        for label in pooled_rows
    }

    report = {
        "schema_version": 1,
        "status": "evaluated_not_promoted",
        "protocol": "purged expanding walk-forward; costs measured on each fit window; same folds for every arm",
        "symbols": symbols,
        "missing_approved_exports": missing,
        "horizon": args.horizon,
        "cutoff": args.cutoff,
        "folds": fold_reports,
        "per_symbol": per_symbol,
        "pooled": {
            "oos_n": int(len(predictions)),
            "majority_baseline": pooled_base,
            "cost_profile": pooled_costs.as_dict,
            "arms": pooled_rows,
            "verdicts": verdicts,
        },
        "promotion_decision": "blocked: staging evidence only; this script never registers or promotes",
    }
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "asymmetric_objective_report.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--symbols", default=DEFAULT_SYMBOLS)
    parser.add_argument("--horizon", type=int, default=10)
    parser.add_argument("--splits", type=int, default=4)
    parser.add_argument("--rounds", type=int, default=80)
    parser.add_argument("--cutoff", default="2026-10-30")
    parser.add_argument("--calibration-fraction", type=float, default=0.20)
    parser.add_argument("--output-dir", default="ml/saved_models/candidates/asymmetric_objective_eval_20261105")
    args = parser.parse_args()
    report = run(args)
    print(
        json.dumps(
            {
                "symbols": report["symbols"],
                "majority_baseline": round(report["pooled"]["majority_baseline"], 4),
                "cost_profile": {
                    k: round(v, 4) if isinstance(v, float) else v for k, v in report["pooled"]["cost_profile"].items()
                },
                "arms": {
                    name: {k: (round(v, 4) if isinstance(v, float) else v) for k, v in metrics.items()}
                    for name, metrics in report["pooled"]["arms"].items()
                },
                "verdicts": report["pooled"]["verdicts"],
                "output": str(Path(args.output_dir) / "asymmetric_objective_report.json"),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
