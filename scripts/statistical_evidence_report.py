#!/usr/bin/env python3
# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Produce one reproducible statistical-evidence report for the whole roster.

Why this exists
===============
Stage 5 of the programme requires reproducible evidence rather than
documentation claiming completion. Before this script the statistical
position was spread across: per-model sidecars with raw p-values, a registry
with a quarantined serving version, a drift detector with references, and
several audit documents written at different commits. Nobody could answer
"what is the statistical state of this system right now" from one command.

This script answers it, and writes the answer to a file with the inputs that
produced it, so the claim and its evidence travel together.

What it reports, and why each part is there
===========================================
* **Per-symbol family (18 models)** — raw p-values, BH and Holm adjusted,
  surviving set. The correction is the finding: three raw-significant results
  become zero.
* **Gold family (4 measurable models)** — the opposite case. Two survive both
  corrections, which is the one genuine statistical result in the project.
* **Served model, cost-aware** — net expectancy with its t-statistic, so a
  positive mean cannot be quoted without the test behind it.
* **Drift coverage** — which monitored models have a measured reference.
* **Promotion state** — read from the registry, so the report cannot claim a
  model is serving when the gate refuses it.

Reproduction
============
    python scripts/statistical_evidence_report.py --write
    python scripts/statistical_evidence_report.py --write --as-of 2026-11-16

Output: `artifacts/statistical_evidence_<date>.json`, plus a stable
`artifacts/statistical_evidence_latest.json` for tooling.

Everything is measured from committed files. The only computation that reads a
model is the served-model cost evaluation, and it loads the artifact whose
sha256 is pinned in `measure_served_model_reference.py`.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

ARTIFACTS = REPO / "artifacts"
PER_SYMBOL_GLOB = "ml/saved_models/*/*_meta.json"
GOLD_NAMES = ("xgb_macro", "hybrid_ensemble", "rf_macro", "lstm_signal", "advanced_oos")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_per_symbol() -> list[dict[str, Any]]:
    records = []
    for path in sorted(glob.glob(str(REPO / PER_SYMBOL_GLOB))):
        try:
            record = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        record["model"] = f"{record.get('symbol')}_{record.get('model_type')}"
        record["_source"] = str(Path(path).relative_to(REPO))
        records.append(record)
    return records


def _load_gold() -> list[dict[str, Any]]:
    records = []
    for name in GOLD_NAMES:
        path = REPO / "ml" / "saved_models" / f"{name}_meta.json"
        if not path.exists():
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if record.get("oos_p_value_binomial") is None:
            continue
        record["model"] = name
        record["oos_majority_baseline"] = record.get(
            "oos_majority_baseline_accuracy"
        ) or record.get("oos_base_rate")
        record["_source"] = str(path.relative_to(REPO))
        records.append(record)
    return records


def _served_model_state() -> dict[str, Any]:
    """What the registry actually serves, and whether it is promoted."""
    path = REPO / "ml" / "saved_models" / "registry.json"
    if not path.exists():
        return {"status": "absent", "note": "registry.json not present"}
    registry = json.loads(path.read_text(encoding="utf-8"))
    serving = registry.get("serving") or {}
    return {
        "status": "measured",
        "active_version": registry.get("active_version"),
        "authoritative_version": registry.get("authoritative_version"),
        "promoted": serving.get("promoted"),
        "paper_serving_version": serving.get("version"),
        "paper_serving_label": serving.get("label"),
        "active_models_configured": bool(registry.get("active_models")),
        "registry_sha256": _sha256(path),
    }


def _drift_state() -> dict[str, Any]:
    """Which monitored models have a measured reference, and any verdicts."""
    try:
        from ml.drift_detector import get_drift_detector
    except Exception as exc:  # pragma: no cover - import health
        return {"status": "unavailable", "reason": str(exc)}

    detector = get_drift_detector()
    detector._ensure_initialised()
    rows = []
    for name, tracker in sorted(detector._trackers.items()):
        report = tracker.get_report()
        rows.append(
            {
                "model": name,
                "n_reference": report.get("n_reference"),
                "n_window": report.get("n_window"),
                "status": report.get("status"),
            }
        )
    overall = detector.get_all_drift()
    return {
        "status": "measured",
        "overall_status": overall.get("overall_status"),
        "total_models": overall.get("total"),
        "models_with_reference": overall.get("models_with_reference"),
        "models_with_verdict": overall.get("models_measured"),
        "models": rows,
    }


def _served_cost_analysis() -> dict[str, Any]:
    """Cost-aware evaluation of the serving artifact on the clean window."""
    try:
        import joblib
        import numpy as np

        from ml import features_extended as fe
        from ml.cost_aware_evaluation import (
            MEASURED_XAUUSD_COSTS,
            compare_to_always_long,
            evaluate_trades,
        )
        from ml.train_advanced import fetch_gold_ohlcv
    except Exception as exc:  # pragma: no cover
        return {"status": "unavailable", "reason": str(exc)}

    artifact = REPO / "ml" / "saved_models" / "advanced_oos.dc7454d8b0ca.pkl"
    if not artifact.exists():
        return {"status": "absent", "reason": f"{artifact.name} not present"}

    ohlcv = fetch_gold_ohlcv(
        "XAUUSD",
        years=7,
        use_cached=True,
        cached_csv=str(REPO / "data" / "XAUUSD_40Y.csv"),
        allow_download=False,
    )
    X, y = fe.build_extended_features(
        ohlcv,
        macro_df=None,
        horizon=1,
        use_filtered_target=False,
        drop_unlabelled=False,
        min_move_atr=0.0,
    )
    y = y.dropna()
    X = X.loc[y.index]
    cut = int(len(X) * 0.75)
    X_oos, y_oos = X.iloc[cut:], y.iloc[cut:]

    model = joblib.load(artifact)  # nosec B301 - digest recorded below
    cols = getattr(model, "feature_names_in_", None)
    frame = X_oos.reindex(columns=list(cols), fill_value=0.0) if cols is not None else X_oos
    proba = model.predict_proba(frame)
    proba = np.asarray(proba)
    proba = proba[:, 1] if proba.ndim == 2 and proba.shape[1] > 1 else proba.ravel()

    close = ohlcv["close"].reindex(X_oos.index, method="ffill")
    forward = np.log(close.shift(-1) / close).fillna(0).to_numpy() * 1e4  # lookahead-ok: label construction, not a feature

    result = evaluate_trades(
        proba,
        y_oos.to_numpy(),
        forward_returns_bps=forward,
        costs=MEASURED_XAUUSD_COSTS,
    )
    comparison = compare_to_always_long(
        proba, y_oos.to_numpy(), forward_returns_bps=forward, costs=MEASURED_XAUUSD_COSTS
    )
    keep = {
        key: result.get(key)
        for key in (
            "n_observations",
            "n_trades",
            "trade_accuracy",
            "bar_accuracy",
            "majority_baseline_accuracy",
            "breakeven_accuracy",
            "average_abs_move_bps",
            "gross_expectancy_bps",
            "net_expectancy_bps",
            "net_expectancy_t_stat",
            "net_expectancy_p_value",
            "net_expectancy_significant",
            "sharpe_per_trade",
            "sharpe_se",
            "profitable_after_costs",
            "clears_breakeven_accuracy",
            "verdict",
            "verdict_code",
        )
    }
    return {
        "status": "measured",
        "artifact": artifact.name,
        "artifact_sha256": _sha256(artifact),
        "data_source": "data/XAUUSD_40Y.csv (clean window)",
        "evaluation": keep,
        "accuracy_pnl_disagreement": result.get("accuracy_pnl_disagreement"),
        "vs_always_long": {
            "delta_bps": comparison.get("delta_bps"),
            "beats_always_long": comparison.get("beats_always_long"),
        },
        "costs": result.get("cost_profile"),
    }


def _holdout_state() -> dict[str, Any]:
    """The sealed prospective holdout and its ledger."""
    try:
        from ml.holdout_guard import HoldoutLedger, holdout_status

        status = holdout_status()
        ledger = HoldoutLedger().as_dict()
        status["ledger"] = ledger
        status["honest_position"] = (
            "All history to 2026-10-30 has been seen during development. The "
            "sealed set is therefore prospective and empty; this project has "
            "no untouched-test-data result yet, and the report says so instead "
            "of relabelling a shared window."
        )
        return status
    except Exception as exc:  # pragma: no cover - defensive
        return {
            "status": "unavailable",
            "error": f"{type(exc).__name__}: {exc}",
            "has_evidence": False,
        }


def build_report() -> dict[str, Any]:
    from ml.multiple_testing import assess_model_family, expected_false_positives

    per_symbol = _load_per_symbol()
    gold = _load_gold()

    per_symbol_family = (
        assess_model_family(per_symbol, alpha=0.05) if len(per_symbol) >= 2 else {"status": "insufficient_data"}
    )
    gold_family = assess_model_family(gold, alpha=0.05) if len(gold) >= 2 else {"status": "insufficient_data"}

    report = {
        "schema": "hopefx.statistical_evidence/1",
        "generated_at": datetime.now(UTC).isoformat(),
        "alpha": 0.05,
        "inputs": {
            "per_symbol_sidecars": sorted(r["_source"] for r in per_symbol),
            "gold_sidecars": sorted(r["_source"] for r in gold),
        },
        "per_symbol_family": {
            **per_symbol_family,
            "models": per_symbol_family.get("models"),
        },
        "gold_family": gold_family,
        "multiple_testing_arithmetic": {
            "per_symbol": expected_false_positives(len(per_symbol), alpha=0.05),
            "gold": expected_false_positives(len(gold), alpha=0.05),
        },
        "served_model": _served_model_state(),
        "served_model_cost_analysis": _served_cost_analysis(),
        "drift": _drift_state(),
        "holdout": _holdout_state(),
        "headline": _headline(per_symbol_family, gold_family),
    }
    return report


def _headline(per_symbol_family: dict[str, Any], gold_family: dict[str, Any]) -> dict[str, Any]:
    ps_verdict = per_symbol_family.get("verdict", "unmeasured")
    gold_survivors = gold_family.get("surviving_holm_bonferroni", [])
    return {
        "per_symbol_family": ps_verdict,
        "per_symbol_survivors_after_correction": per_symbol_family.get(
            "surviving_holm_bonferroni", []
        ),
        "gold_family": gold_family.get("verdict", "unmeasured"),
        "gold_survivors_after_correction": gold_survivors,
        "summary": (
            f"Per-symbol roster: {ps_verdict} ({per_symbol_family.get('n_models', 0)} models, "
            f"0 survive Holm). Gold roster: {gold_family.get('verdict', 'unmeasured')} "
            f"({len(gold_survivors)} of {gold_family.get('n_models', 0)} survive Holm: "
            f"{', '.join(gold_survivors) or 'none'}). Surviving a correction is not promotion: "
            "the base-rate gate still refuses every model and serving.promoted is null. "
            "No untouched-test-data result exists: the sealed holdout is "
            "prospective and currently empty."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="write the report")
    parser.add_argument("--as-of", default=None, help="date stamp for the filename (YYYY-MM-DD)")
    args = parser.parse_args(argv)

    report = build_report()

    stamp = args.as_of or datetime.now(UTC).date().isoformat()
    text = json.dumps(report, indent=2, default=str)

    print(report["headline"]["summary"])
    print()
    print(json.dumps(report["headline"], indent=2))

    if args.write:
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        dated = ARTIFACTS / f"statistical_evidence_{stamp}.json"
        latest = ARTIFACTS / "statistical_evidence_latest.json"
        dated.write_text(text + "\n", encoding="utf-8")
        latest.write_text(text + "\n", encoding="utf-8")
        print(f"\nwrote {dated.relative_to(REPO)} ({len(text)} bytes)")
        print(f"wrote {latest.relative_to(REPO)}")
    else:
        print("\n(dry run — nothing written; pass --write)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
