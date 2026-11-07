#!/usr/bin/env python3
# HOPEFX-AI-TRADING — Gate M: ML edge regression guard.
#
# Runs ml/ab_baseline.py on a pinned dataset and fails if the ML model stops
# beating the rule baseline on the leakage-safe OOS split. This catches silent
# regressions in the ML edge (bad feature changes, label leakage, model
# degradation) that unit tests cannot see.
#
# Thresholds (env-overridable):
#   AB_MIN_LIFT     default 0.0   — ML directional accuracy must be >= baseline
#                                   (observed lift is ~+0.03 on XAUUSD_40Y, so a
#                                   0.0 floor leaves ~3pp of headroom — not flaky).
#   AB_MIN_ML_ACC   default 0.52  — ML accuracy sanity floor (must beat a coin).
#   AB_CSV          default data/XAUUSD_40Y.csv
#   AB_HORIZON      default 5
#   AB_OOS_YEARS    default 3
#
# The A/B trains an XGBoost with a fixed random_state on a committed CSV, so the
# result is deterministic.
#
# A SKIP IS NOT A PASS.  This gate used to exit 0 when the dataset was missing,
# so a deleted, renamed or mis-pointed CSV turned the ML edge guard off and left
# CI green.  The dataset is *committed to the repository*, so its absence is a
# real problem rather than an environmental quirk, and the same is true of the
# ML dependencies in any environment that runs this gate.
#
# Both now fail closed.  Set AB_ALLOW_SKIP=1 to restore the old behaviour for a
# local run in an environment that deliberately lacks them — never in CI, which
# is the one place a silent skip costs something.
#
# Exits 0 on pass, 1 when the ML edge has regressed below threshold, and 1 when
# the gate could not measure anything (unless AB_ALLOW_SKIP=1).
from __future__ import annotations

import importlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
REPORT_PATH = REPO_ROOT / "ml" / "saved_models" / "ab_baseline_report.json"


def _skip(msg: str) -> int:
    """Report an unmeasured run.

    Rule 2: an unmeasured value is absent, never zero. Exiting 0 here made
    "the ML edge is intact" and "nobody checked" indistinguishable to every
    reader of the CI summary.
    """
    if os.getenv("AB_ALLOW_SKIP", "").strip().lower() in ("1", "true", "yes"):
        print(f"Gate M SKIPPED — {msg} (AB_ALLOW_SKIP is set)")
        return 0
    print(f"Gate M FAILED — could not measure the ML edge: {msg}")
    print("The dataset is committed to this repository, so its absence is a defect.")
    print("Set AB_ALLOW_SKIP=1 only for a local run that deliberately lacks it.")
    return 1


def main() -> int:
    csv = os.getenv("AB_CSV", "data/XAUUSD_40Y.csv")
    horizon = os.getenv("AB_HORIZON", "5")
    oos_years = os.getenv("AB_OOS_YEARS", "3")
    try:
        min_lift = float(os.getenv("AB_MIN_LIFT", "0.0"))
        min_ml_acc = float(os.getenv("AB_MIN_ML_ACC", "0.52"))
    except ValueError as exc:
        print(f"Gate M FAILED — invalid threshold configuration: {exc}")
        return 1
    if not math.isfinite(min_lift) or not math.isfinite(min_ml_acc):
        print("Gate M FAILED — thresholds must be finite numbers")
        return 1
    if not 0.0 <= min_ml_acc <= 1.0:
        print("Gate M FAILED — AB_MIN_ML_ACC must be between 0 and 1")
        return 1

    csv_path = REPO_ROOT / csv
    if not csv_path.exists():
        return _skip(f"dataset not found: {csv}")

    try:
        import xgboost  # noqa: F401

        importlib.import_module("sklearn")
    except ImportError as exc:
        return _skip(f"ML deps unavailable ({exc})")

    print(f"Gate M — running A/B: csv={csv} horizon={horizon} oos_years={oos_years}")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ml.ab_baseline",
            "--csv",
            str(csv_path),
            "--horizon",
            horizon,
            "--oos-years",
            oos_years,
        ],
        cwd=str(REPO_ROOT),
        check=False,
    )
    if result.returncode != 0:
        print(f"Gate M FAILED — ml.ab_baseline exited {result.returncode}")
        return 1

    if not REPORT_PATH.exists():
        print(f"Gate M FAILED — report not produced at {REPORT_PATH}")
        return 1

    try:
        report = json.loads(REPORT_PATH.read_text())
        lift = float(report["ml_accuracy_lift"])
        ml_acc = float(report["ml"]["accuracy"])
        base_acc = float(report["baseline"]["accuracy"])
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        print(f"Gate M FAILED — invalid or incomplete report: {exc}")
        return 1
    metrics = (lift, ml_acc, base_acc)
    if any(not math.isfinite(value) for value in metrics):
        print("Gate M FAILED — report metrics must be finite numbers")
        return 1
    if any(value < 0.0 or value > 1.0 for value in (ml_acc, base_acc)):
        print("Gate M FAILED — accuracy metrics must be between 0 and 1")
        return 1

    print(
        f"Gate M — baseline_acc={base_acc:.3f} ml_acc={ml_acc:.3f} "
        f"lift={lift:+.3f} (min_lift={min_lift:+.3f}, min_ml_acc={min_ml_acc:.3f})"
    )

    failures = []
    if lift < min_lift:
        failures.append(f"ML lift {lift:+.3f} < required {min_lift:+.3f} — the ML no longer beats the rule baseline")
    if ml_acc < min_ml_acc:
        failures.append(f"ML accuracy {ml_acc:.3f} < floor {min_ml_acc:.3f}")

    if failures:
        print("Gate M FAILED — ML edge regression:")
        for f in failures:
            print(f"  • {f}")
        print("See docs/AB_ML_VS_BASELINE.md. Investigate features/labels/model before merging.")
        return 1

    print("Gate M PASSED — ML still beats the rule baseline on the leakage-safe OOS split.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
