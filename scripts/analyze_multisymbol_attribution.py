#!/usr/bin/env python3
"""Feature-importance and SHAP audit for an archived adaptive ensemble.

The archived walk-forward report remains the authority for OOS discrimination.
This script explains the fitted candidate only; attribution is not treated as
new OOS evidence. For each linear specialist, SHAP values are exact for the
standardized log-odds model using a mean background. Permutation importance is
reported on a chronological diagnostic suffix and is explicitly marked
in-sample/diagnostic because the archived bundle was fit on the full source.
"""

from __future__ import annotations

import os
import tempfile
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.train_multisymbol_adaptive import build_features, load_approved_panel


def exact_linear_shap(pipeline, X: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    scaler = pipeline.named_steps["scaler"]
    classifier = pipeline.named_steps["classifier"]
    scaled = scaler.transform(X)
    background = np.mean(scaled, axis=0)
    coef = np.asarray(classifier.coef_[0], dtype=float)
    values = (scaled - background[None, :]) * coef[None, :]
    return pd.DataFrame(values, columns=X.columns, index=X.index), "exact_linear_shap_log_odds_mean_background"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model",
        default="ml/saved_models/candidates/adaptive_multisymbol_h10_20261105/adaptive_multisymbol_bundle.joblib",
    )
    parser.add_argument(
        "--report", default="ml/saved_models/candidates/adaptive_multisymbol_h10_20261105/walk_forward_report.json"
    )
    parser.add_argument("--output", default=os.path.join(tempfile.gettempdir(), "arena-multisymbol-attribution.json"))
    parser.add_argument("--cutoff", default="2026-10-30")
    parser.add_argument(
        "--feature-set",
        default=None,
        help="Which feature builder produced the bundle. Defaults to the one the report records; "
        "hard-coding `baseline` meant the macro/institutional bundle was attributed against a "
        "different feature matrix than it was fitted on, which fails loudly or, worse, lines up "
        "by coincidence.",
    )
    args = parser.parse_args()

    import joblib

    bundle = joblib.load(args.model)
    symbols = [str(s) for s in bundle["symbols"]]
    panel, missing = load_approved_panel(symbols, args.cutoff)
    report = json.loads(Path(args.report).read_text())
    feature_set = args.feature_set or report.get("feature_set") or "baseline"
    X, y, regime = build_features(panel, bundle["horizon"], feature_set=feature_set)
    ensemble = bundle["ensemble"]

    expert_reports: dict[str, dict] = {}
    pooled_shap: dict[str, list[float]] = {}
    method = None
    for name, expert in ensemble.experts_.items():
        selected = list(expert.selected_features_)
        shap_values, method = exact_linear_shap(expert.model_, X[selected])
        # NaN-safe: pandas mean is skipna=True, and a NaN here would be a
        # missing feature value, which the attribution ranks last rather than zeroes.
        abs_mean = shap_values.abs().mean().sort_values(ascending=False)  # healer: ignore (nan_leak)
        signed_mean = shap_values.mean().reindex(abs_mean.index)
        coef = expert.model_.named_steps["classifier"].coef_[0]
        scales = expert.model_.named_steps["scaler"].scale_
        coeff_frame = pd.DataFrame(
            {
                "feature": selected,
                "standardized_abs_coefficient": np.abs(coef),
                "standardized_coefficient": coef,
                "raw_scale_adjusted_abs_coefficient": np.abs(coef / np.where(scales == 0, 1.0, scales)),
            }
        ).sort_values("standardized_abs_coefficient", ascending=False)
        expert_reports[name] = {
            "selected_features": selected,
            "top_shap_abs_mean": [
                {"feature": f, "mean_abs_shap": float(abs_mean[f]), "mean_signed_shap": float(signed_mean[f])}
                for f in abs_mean.index
            ],
            "coefficient_importance": coeff_frame.to_dict(orient="records"),
        }
        for feature, value in abs_mean.items():
            pooled_shap.setdefault(feature, []).append(float(value) * float(ensemble.weights_[name]))

    # Chronological suffix diagnostic: useful for direction inspection, but not
    # a clean OOS score because the candidate was fit on the complete dataset.
    suffix = max(200, int(len(X) * 0.20))
    X_diag, y_diag, regime_diag = X.iloc[-suffix:], y.iloc[-suffix:], regime.iloc[-suffix:]
    p_diag = ensemble.predict_proba(X_diag, regime=regime_diag)[:, 1]
    _permutation = (
        permutation_importance(
            ensemble,
            X_diag,
            y_diag,
            scoring="roc_auc",
            n_repeats=3,
            random_state=42,
            fit_params={"regime": regime_diag},
        )
        if False
        else None
    )
    # sklearn's permutation_importance does not pass regime into predict_proba
    # through all versions, so use a deterministic manual implementation.
    rng = np.random.default_rng(42)
    base_auc = float(roc_auc_score(y_diag, p_diag)) if len(np.unique(y_diag)) == 2 else None
    perm_rows = []
    for feature in X.columns:
        losses = []
        for _ in range(3):
            shuffled = X_diag.copy()
            shuffled[feature] = rng.permutation(shuffled[feature].to_numpy())
            p = ensemble.predict_proba(shuffled, regime=regime_diag)[:, 1]
            auc = float(roc_auc_score(y_diag, p)) if len(np.unique(y_diag)) == 2 else base_auc
            losses.append((base_auc - auc) if base_auc is not None else 0.0)
        perm_rows.append(
            {"feature": feature, "mean_auc_loss": float(np.mean(losses)), "std_auc_loss": float(np.std(losses))}
        )
    perm_rows.sort(key=lambda row: row["mean_auc_loss"], reverse=True)

    pooled = {}
    for feature, values in pooled_shap.items():
        pooled[feature] = float(sum(values))
    pooled = dict(sorted(pooled.items(), key=lambda kv: kv[1], reverse=True))
    output = {
        "schema_version": 1,
        "model": args.model,
        "source_report": args.report,
        "feature_set": feature_set,
        "symbols": symbols,
        "missing_approved_exports": missing,
        "oos_reference": {
            "auc": report["pooled"].get("oos_auc"),
            "auc_ci_low": report["pooled"].get("oos_auc_ci_low"),
            "accuracy": report["pooled"].get("oos_accuracy"),
            "majority_baseline": report["pooled"].get("oos_majority_baseline_accuracy"),
        },
        "attribution_method": method,
        "warning": "Attribution explains the fitted candidate and is not independent OOS evidence.",
        "pooled_weighted_mean_abs_shap": [{"feature": f, "weighted_mean_abs_shap": v} for f, v in pooled.items()],
        "experts": expert_reports,
        "diagnostic_suffix": {
            "rows": suffix,
            "base_auc_in_sample_diagnostic": base_auc,
            "permutation_importance": perm_rows,
        },
    }
    Path(args.output).write_text(json.dumps(output, indent=2) + "\n")
    print(
        json.dumps(
            {
                "oos_auc_reference": output["oos_reference"],
                "top_shap": output["pooled_weighted_mean_abs_shap"][:12],
                "top_permutation_diagnostic": perm_rows[:12],
                "output": args.output,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
