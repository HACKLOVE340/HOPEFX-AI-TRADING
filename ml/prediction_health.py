# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Is the fitted object a classifier, or a predicate that always says the same thing?

Why this module exists
----------------------
Sixty model configurations were rejected for "no edge in the data". The symptom
every time was a model that predicted the majority class for every input, and the
signature was an OOS accuracy identical to the same-window base rate to four
decimal places. Root-caused 2026-11-14 (`docs/audit/RETRAIN-COLLAPSE-ROOT-CAUSE.md`):
`CalibratedClassifierCV(cv=3, method="isotonic")` averages three isotonic maps,
one of which had a fitted floor of 0.500 — it could not emit a value below 0.5 —
which floors the ensemble's output above 0.5 for almost every input.

The pipeline reported that as a model. Accuracy, AUC and a Sharpe were all
computed from it, and the numbers were believable because they were *correctly
computed from a degenerate object*. Nothing in the training path asked the
question this module asks: **does this thing actually distinguish anything?**

The checks are deliberately about the OUTPUT DISTRIBUTION, not about accuracy.
Accuracy cannot tell the two cases apart — that is the whole problem. A model
predicting the prior scores the prior, and looks exactly like a model with no
skill.

Design notes
------------
* Every function returns findings, never raises on a bad model. A caller decides
  whether a degenerate prediction distribution is a warning or a refusal; this
  module is the measurement, not the policy.
* Thresholds are arguments with stated defaults, not constants buried in the
  logic, so a caller with a genuine reason can differ without editing this file.
* `None` and NaN are treated as findings. A model that returns NaN for some rows
  is not healthy, and silently dropping those rows hides a real fault.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

#: Above this share of one class, a prediction vector is a constant with noise.
#: Not 0.5 + epsilon: a genuine classifier on a 55/45 problem can legitimately sit
#: at 70/30. 0.85 is where the output stops carrying information about the input.
DEFAULT_MAX_SINGLE_CLASS_SHARE = 0.85

#: An isotonic floor at or above this makes a fold structurally incapable of
#: emitting the negative class. Exactly the measured defect.
DEFAULT_MAX_ISOTONIC_FLOOR = 0.50

#: Minimum distinct probability values. A calibrated model on 500+ rows that emits
#: fewer than this many distinct values is not varying with its input.
DEFAULT_MIN_DISTINCT = 10


@dataclass
class PredictionHealth:
    """What a prediction vector actually is, measured."""

    n: int = 0
    up_share: float = 0.0
    mean_probability: float = 0.0
    p05: float = 0.0
    median: float = 0.0
    p95: float = 0.0
    distinct: int = 0
    n_non_finite: int = 0
    findings: list[str] = field(default_factory=list)

    @property
    def healthy(self) -> bool:
        return not self.findings

    def summary(self) -> str:
        if self.n == 0:
            return "prediction health: no predictions"
        head = (
            f"n={self.n} up_share={self.up_share:.3f} "
            f"p05/50/95={self.p05:.3f}/{self.median:.3f}/{self.p95:.3f} "
            f"distinct={self.distinct}"
        )
        if self.healthy:
            return f"prediction health: OK — {head}"
        return f"prediction health: DEGENERATE — {head} — " + "; ".join(self.findings)


def check_probabilities(
    probabilities: Any,
    *,
    max_single_class_share: float = DEFAULT_MAX_SINGLE_CLASS_SHARE,
    min_distinct: int = DEFAULT_MIN_DISTINCT,
) -> PredictionHealth:
    """Measure whether a P(class 1) vector varies with anything.

    Returns a :class:`PredictionHealth` whose ``findings`` list is empty for a
    usable classifier distribution. Does not raise on a bad vector.
    """
    health = PredictionHealth()
    try:
        p = np.asarray(probabilities, dtype=float).ravel()
    except (TypeError, ValueError) as exc:
        health.findings.append(f"predictions are not numeric: {exc}")
        return health

    if p.size == 0:
        health.findings.append("no predictions were produced")
        return health

    finite = np.isfinite(p)
    health.n = int(p.size)
    health.n_non_finite = int((~finite).sum())
    if health.n_non_finite:
        # Named before anything else: NaN comparisons silently make the share
        # checks meaningless, and a caller that drops them hides the fault.
        health.findings.append(f"{health.n_non_finite} of {health.n} predictions are not finite")
    if not finite.any():
        return health

    good = p[finite]
    health.up_share = float((good > 0.5).mean())  # healer: ignore -- good is finite and non-empty
    health.mean_probability = float(good.mean())
    health.p05, health.median, health.p95 = (float(v) for v in np.percentile(good, [5, 50, 95]))
    health.distinct = int(np.unique(good).size)

    # The collapse. Both directions matter: a model that says "down" always is as
    # broken as one that says "up" always, and only one of them was noticed.
    if health.up_share >= max_single_class_share:
        health.findings.append(
            f"{health.up_share:.1%} of predictions are 'up' (limit {max_single_class_share:.0%}); "
            "the output does not depend on the input"
        )
    elif health.up_share <= (1.0 - max_single_class_share):
        health.findings.append(
            f"{health.up_share:.1%} of predictions are 'up', i.e. "
            f"{1 - health.up_share:.1%} are 'down' (limit "
            f"{1 - max_single_class_share:.0%}); the output does not depend on the input"
        )

    if health.distinct < min_distinct:
        health.findings.append(
            f"only {health.distinct} distinct probability value(s) for {health.n} rows "
            f"(need {min_distinct}); a calibrated model must vary with its input"
        )

    if not (0.0 <= health.mean_probability <= 1.0):
        health.findings.append(f"mean probability {health.mean_probability:.4f} is not in [0,1]")

    return health


def check_calibration_folds(
    fitted: Any,
    *,
    max_floor: float = DEFAULT_MAX_ISOTONIC_FLOOR,
) -> PredictionHealth:
    """Inspect a `CalibratedClassifierCV`'s per-fold maps for a structural floor.

    A fold whose isotonic curve never drops below *max_floor* cannot emit the
    negative class. That is not a subtle calibration error: the fold contributes a
    constant to the ensemble average, and one such fold among three floors the
    result.

    Accepts anything with ``calibrated_classifiers_`` (sklearn's calibrated CV) or
    an empty/absent attribute, in which case the finding says the check could not
    be performed rather than passing silently.
    """
    health = PredictionHealth()
    classifiers = getattr(fitted, "calibrated_classifiers_", None)
    if classifiers is None and hasattr(fitted, "named_steps"):
        for step in fitted.named_steps.values():
            classifiers = getattr(step, "calibrated_classifiers_", None)
            if classifiers is not None:
                break
    if not classifiers:
        health.findings.append(
            "no calibrated_classifiers_ found, so the per-fold maps could not be "
            "inspected; this check did not run (it is not a pass)"
        )
        return health

    health.n = len(classifiers)
    floors: list[float] = []
    for fold, calibrated in enumerate(classifiers):
        calibrators = getattr(calibrated, "calibrators", None)
        if not calibrators:
            health.findings.append(f"fold {fold} exposes no calibrator")
            continue
        y_thresholds = getattr(calibrators[0], "y_thresholds_", None)
        if y_thresholds is None or len(y_thresholds) == 0:
            health.findings.append(f"fold {fold} has no fitted isotonic thresholds")
            continue
        floor = float(np.min(y_thresholds))
        floors.append(floor)
        if floor >= max_floor:
            health.findings.append(
                f"fold {fold} has isotonic floor {floor:.3f} >= {max_floor:.2f}: "
                "this fold can never predict the negative class, and with "
                f"{len(classifiers)} folds it floors the averaged probability"
            )
    health.p05 = min(floors) if floors else 0.0
    health.p95 = max(floors) if floors else 0.0
    return health


def assert_usable(probabilities: Any, *, context: str = "model") -> PredictionHealth:
    """`check_probabilities` that raises when the output is degenerate.

    For call sites that must not proceed — a training run about to report metrics
    for an object that cannot classify, for example.
    """
    health = check_probabilities(probabilities)
    if not health.healthy:
        raise ValueError(f"{context} produced a degenerate prediction distribution: {health.summary()}")
    return health
