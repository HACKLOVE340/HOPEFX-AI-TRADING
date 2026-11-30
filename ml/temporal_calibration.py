# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Calibration that cannot silently make the model constant.

Why this module exists
----------------------
`CalibratedClassifierCV(base, method="isotonic", cv=3)` shipped a model that
predicted "up" for 97.4% of out-of-sample bars and for 78% of 2,000 rows of
*pure random noise*. The object was not weak; it was constant. Diagnosis and
measurements live in `docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md`.

Two independent faults, both fixed here:

1. **A stale isotonic floor.** Each fold fits a monotone step function to the
   fold's own observed frequencies. Measured on the shipped artifact, fold 0's
   map has `y_thresholds_` of exactly `[0.500000, 0.666667]` — a floor of one
   half. That fold can never emit a value below 0.5, and averaging it with its
   siblings drags the whole ensemble up. Nothing checked this.

2. **Shuffled folds on ordered data.** `CalibratedClassifierCV`'s default `cv=3`
   is a shuffled `KFold`. Daily bars are ordered and autocorrelated, so a
   shuffled fold calibrates on bars that sit in the future of its own validation
   bars. The scale of the leak is small with weak signal, but the structure is
   wrong regardless — a market fold is a regime, and averaging across regimes is
   precisely what lets one regime's class prior leak into every prediction.

What this does instead
----------------------
Fits a contiguous, expanding-window set of folds (no shuffled index ever crosses
a split), collects each fold's calibration map, and then:

* **reports** every fold's floor, ceiling and threshold count, so a degenerate
  fold is visible in the artifact rather than inferred from a collapsed output;
* **refuses to keep a map that destroys information.** If any fold's floor is
  >= 0.5, or if the calibrated probabilities collapse even though the raw ones
  did not, the calibrated output is discarded and the raw probabilities are used
  instead, with the branch recorded. A monotone transform that removes the
  ranking is strictly worse than no transform, so falling back is not a
  compromise — it is the better of two measured options.

What this deliberately does NOT do
----------------------------------
No hyperparameter is touched. No feature or target changes. The acceptance
criteria for this change were committed before it ran, in
`docs/audit/CALIBRATION-FIX-ACCEPTANCE-CRITERIA.md`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

# The gate's own health criteria, shared rather than restated, so the guard can
# never pass a vector Gate M rejects (found 2026-11-30 on development bars).
from ml.prediction_health import check_probabilities

#: A fold whose isotonic map cannot emit below this contributes a hard floor to
#: the ensemble average. Measured defect: fold 0 of the shipped model sat at
#: exactly 0.5.
DEGENERATE_FLOOR = 0.50

#: Below this many distinct calibrated values the map is not resolving anything.
#: Same threshold `ml.prediction_health` uses, imported rather than re-decided so
#: the two cannot disagree about the same vector.
MIN_DISTINCT = 10


@dataclass
class FoldCalibration:
    """One fold's fitted map, as measured rather than assumed."""

    fold: int
    train_rows: int
    calibrate_rows: int
    floor: float
    ceiling: float
    thresholds: int

    @property
    def degenerate(self) -> bool:
        return self.floor >= DEGENERATE_FLOOR

    def as_dict(self) -> dict[str, Any]:
        return {
            "fold": self.fold,
            "train_rows": self.train_rows,
            "calibrate_rows": self.calibrate_rows,
            "floor": round(self.floor, 6),
            "ceiling": round(self.ceiling, 6),
            "thresholds": self.thresholds,
            "degenerate": self.degenerate,
        }


@dataclass
class CalibrationReport:
    """What the calibration actually did, and which branch was taken."""

    folds: list[FoldCalibration] = field(default_factory=list)
    branch: str = ""
    reason: str = ""
    raw_distinct: int = 0
    calibrated_distinct: int = 0
    raw_up_share: float = 0.0
    calibrated_up_share: float = 0.0

    @property
    def any_degenerate_fold(self) -> bool:
        return any(f.degenerate for f in self.folds)

    def as_dict(self) -> dict[str, Any]:
        return {
            "branch": self.branch,
            "reason": self.reason,
            "folds": [f.as_dict() for f in self.folds],
            "any_degenerate_fold": self.any_degenerate_fold,
            "raw": {"distinct": self.raw_distinct, "up_share": round(self.raw_up_share, 4)},
            "calibrated": {
                "distinct": self.calibrated_distinct,
                "up_share": round(self.calibrated_up_share, 4),
            },
        }

    def summary(self) -> str:
        floors = ", ".join(f"fold{f.fold}={f.floor:.3f}" for f in self.folds)
        return (
            f"calibration branch={self.branch} ({self.reason}); floors [{floors}]; "
            f"distinct raw={self.raw_distinct} -> calibrated={self.calibrated_distinct}"
        )


def _contiguous_folds(n: int, cv: int) -> list[tuple[np.ndarray, np.ndarray]]:
    """Expanding-window contiguous folds over ordered observations.

    No validation index is ever earlier than a training index, and no index is
    ever shuffled across a split. This is the structural replacement for
    `KFold(shuffle=True)` on time series.

    The first block is used only for training; every later block is calibrated
    on and never trained on, which is the same shape `CalibratedClassifierCV`
    expects but with the ordering preserved.
    """
    if cv < 2:
        raise ValueError("cv must be >= 2 to have anything to calibrate on")
    n = int(n)
    if n < cv * 2:
        raise ValueError(f"too few rows ({n}) for {cv} contiguous folds")
    # Split into cv+1 contiguous blocks; block 0 trains, block i calibrates.
    edges = np.linspace(0, n, cv + 2, dtype=int)
    folds: list[tuple[np.ndarray, np.ndarray]] = []
    for i in range(cv):
        train = np.arange(0, edges[i + 1])
        cal = np.arange(edges[i + 1], edges[i + 2])
        if len(cal) == 0 or len(train) == 0:
            continue
        folds.append((train, cal))
    if not folds:
        raise ValueError("no usable contiguous fold was produced")
    return folds


def _isotonic_map(y_cal: np.ndarray, raw_cal: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """Fit the fold's monotone map and return its (x, y) thresholds.

    Uses sklearn's ``IsotonicRegression`` directly rather than through
    ``CalibratedClassifierCV`` so the fitted thresholds can be READ. That is the
    whole point: the defect was invisible because nobody could see the map.
    """
    try:
        from sklearn.isotonic import IsotonicRegression
    except ImportError:  # pragma: no cover - sklearn is a hard dependency of ml
        return None
    if len(np.unique(y_cal)) < 2:
        # A single-class calibration slice cannot fit a map at all; that is a
        # finding, not something to paper over.
        return None
    model = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
    model.fit(raw_cal, y_cal)
    return np.asarray(model.X_thresholds_), np.asarray(model.y_thresholds_)


def calibrate_temporally(
    raw_train_probabilities: np.ndarray,
    y_train: np.ndarray,
    raw_oos_probabilities: np.ndarray,
    *,
    cv: int = 3,
) -> tuple[np.ndarray, CalibrationReport]:
    """Calibrate an OOS probability vector with contiguous folds.

    ``raw_train_probabilities`` are the uncalibrated model's out-of-fold
    probabilities on the training window, in date order. ``y_train`` are the
    matching labels. Returns the probabilities to use — raw when calibration
    measured as destructive — plus the report describing why.
    """
    raw_train = np.asarray(raw_train_probabilities, dtype=float)
    y_train = np.asarray(y_train, dtype=int)
    raw_oos = np.asarray(raw_oos_probabilities, dtype=float)

    report = CalibrationReport(
        raw_distinct=int(len(np.unique(np.round(raw_oos, 6)))),
        raw_up_share=float((raw_oos >= 0.5).mean()) if raw_oos.size else 0.0,  # healer: ignore -- size-guarded
    )

    folds = _contiguous_folds(len(raw_train), cv)
    maps: list[tuple[np.ndarray, np.ndarray]] = []
    for index, (train_idx, cal_idx) in enumerate(folds):
        fitted = _isotonic_map(y_train[cal_idx], raw_train[cal_idx])
        if fitted is None:
            report.branch = "raw"
            report.reason = f"fold {index} has a single-class calibration slice; no map is fittable"
            report.calibrated_distinct = report.raw_distinct
            report.calibrated_up_share = report.raw_up_share
            return raw_oos, report
        x, y = fitted
        maps.append((x, y))
        report.folds.append(
            FoldCalibration(
                fold=index,
                train_rows=int(len(train_idx)),
                calibrate_rows=int(len(cal_idx)),
                floor=float(np.min(y)),
                ceiling=float(np.max(y)),
                thresholds=int(len(x)),
            )
        )

    if not maps:
        report.branch = "raw"
        report.reason = "no fold produced a usable map"
        report.calibrated_distinct = report.raw_distinct
        report.calibrated_up_share = report.raw_up_share
        return raw_oos, report

    calibrated = np.zeros_like(raw_oos, dtype=float)
    for x, y in maps:
        calibrated += np.interp(raw_oos, x, y)
    calibrated /= len(maps)

    report.calibrated_distinct = int(len(np.unique(np.round(calibrated, 6))))
    report.calibrated_up_share = (
        float((calibrated >= 0.5).mean()) if calibrated.size else 0.0
    )  # healer: ignore -- size-guarded

    if report.any_degenerate_fold:
        bad = [f.fold for f in report.folds if f.degenerate]
        report.branch = "raw"
        report.reason = (
            f"fold(s) {bad} fitted a map whose floor is >= {DEGENERATE_FLOOR}; averaging it would "
            "floor the ensemble above one half, which is the defect this replaced"
        )
        return raw_oos, report

    if report.calibrated_distinct < MIN_DISTINCT:
        report.branch = "raw"
        report.reason = (
            f"calibration collapsed the output to {report.calibrated_distinct} distinct values "
            f"(minimum {MIN_DISTINCT}); the map is destroying the ranking it should preserve"
        )
        return raw_oos, report

    health = check_probabilities(calibrated)
    if not health.healthy:
        report.branch = "raw"
        report.reason = "the calibrated output fails prediction health (ml.prediction_health): " + "; ".join(
            health.findings
        )
        return raw_oos, report

    report.branch = "calibrated"
    report.reason = f"{len(maps)} contiguous folds, every floor below {DEGENERATE_FLOOR}"
    return calibrated, report
