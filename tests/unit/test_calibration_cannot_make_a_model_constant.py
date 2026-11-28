"""Calibration must not be able to make a classifier constant.

Measured 2026-11-14 on the committed artifact, before the change:

    fold0 cls0 IsotonicRegression  y thresholds [0.500000, 0.666667]
    fold1 cls0 IsotonicRegression  y thresholds [0.000000, 0.833333]
    fold2 cls0 IsotonicRegression  y thresholds [0.090909, 0.677778]

Fold 0's map could not emit a value below one half. Averaged with its siblings it
dragged every prediction up, and the ensemble answered "up" for **97.4%** of
out-of-sample bars — and for **78% of 2,000 rows of pure random noise**. That is
not a weak model, it is a constant.

The acceptance criteria for the fix were committed BEFORE it ran, in
`docs/audit/CALIBRATION-FIX-ACCEPTANCE-CRITERIA.md`, so the bar could not be
chosen to match the result.

What the fix turned out to be, and what these tests pin
------------------------------------------------------
Moving to contiguous folds was necessary but NOT sufficient. Re-running with
temporal folds still produced a fold with a floor of 0.531, because isotonic
regression on a weak-signal fold fits a step function whose lowest observed
frequency is the fold's own class prior — which is above one half whenever that
fold happened to run mostly-up. The floor is therefore **intrinsic to isotonic
calibration under weak signal**, not an artifact of shuffled splitting. Both
faults were real; only the second one has a cause the fold layout can fix.

So the load-bearing part of this change is the guard: measure every fold's
floor, and if any is degenerate, **refuse the calibrated output and use the raw
probabilities**, recording which branch ran. A monotone transform that destroys
the ranking is strictly worse than no transform — falling back is the better of
two measured options, not a compromise.

Result on the frozen artifact with the guard in place: up-share 97.4% -> 55.3%,
distinct values 18 -> 756, prediction health OK. Accuracy lift went -0.79 pp ->
-0.53 pp but **remained negative**, which is the pre-registered, expected
outcome stated in the criteria document and is itself the finding.

`--id PREDICTION-COLLAPSE-FROM-CALIBRATION`
"""

from __future__ import annotations

import numpy as np
import pytest

from ml.prediction_health import check_probabilities
from ml.temporal_calibration import (
    DEGENERATE_FLOOR,
    MIN_DISTINCT,
    _contiguous_folds,
    calibrate_temporally,
)


def _noise(n: int, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.clip(0.5 + rng.normal(0, 0.06, n), 0.01, 0.99)


# ---------------------------------------------------------------------------
# The fold layout: ordered, expanding, never leaking a future index backwards
# ---------------------------------------------------------------------------


def test_folds_are_contiguous_and_expanding() -> None:
    """No shuffled index may cross a split. This is the structural replacement."""
    folds = _contiguous_folds(300, 3)
    previous_train_end = -1
    for train_idx, cal_idx in folds:
        assert train_idx[0] == 0, "training must start at the first observation"
        assert np.all(np.diff(train_idx) == 1), "training indices must be contiguous"
        assert np.all(np.diff(cal_idx) == 1), "calibration indices must be contiguous"
        assert cal_idx[0] == train_idx[-1] + 1, "calibration must immediately follow training"
        assert train_idx[-1] > previous_train_end, "the training window must expand"
        previous_train_end = train_idx[-1]


def test_no_calibration_index_is_earlier_than_a_training_index() -> None:
    """The leakage the shuffled default allowed, stated as an explicit invariant."""
    for train_idx, cal_idx in _contiguous_folds(500, 4):
        assert cal_idx.min() > train_idx.max()


def test_a_single_fold_is_refused_rather_than_silently_uncalibrated() -> None:
    with pytest.raises(ValueError):
        _contiguous_folds(100, 1)


# ---------------------------------------------------------------------------
# The guard: a degenerate floor must never reach the output
# ---------------------------------------------------------------------------


def test_a_fold_flooring_above_one_half_forces_the_raw_branch() -> None:
    """The exact defect, reproduced deterministically.

    A fold whose labels run counter to its raw probabilities gives isotonic
    regression nothing monotone to fit, so it projects every input onto the
    fold's own class prior — a constant. With a prior above one half that
    constant is above one half, and the map can never emit the negative class.
    The shipped artifact's fold 0 sat at exactly 0.5; here every fold sits at
    0.618, which is the same fault with a clearer margin.

    Both classes are present in every fold, so this is specifically the FLOOR
    guard firing — the single-class guard cannot be what saves it.
    """
    n_train, n_oos = 900, 400
    y = np.zeros(n_train, dtype=int)
    raw_train = np.zeros(n_train)
    for _, cal in _contiguous_folds(n_train, 3):
        idx = np.arange(cal[0], cal[-1] + 1)
        raw_train[idx] = np.linspace(0.05, 0.95, len(idx))
        # "up" is 62% of every fold, and it sits at the LOW end of the raw
        # probability — the inverse of what a monotone map can represent.
        y[idx] = (np.linspace(0, 1, len(idx)) < 0.62).astype(int)
    raw_oos = np.clip(0.5 + np.linspace(-0.2, 0.2, n_oos), 0.01, 0.99)

    out, report = calibrate_temporally(raw_train, y, raw_oos, cv=3)
    assert report.folds, "no fold produced a map; the scenario no longer reaches the floor check"
    assert report.any_degenerate_fold, (
        "this slice produces a floor above one half; if it no longer does, the scenario changed "
        "and this test is no longer exercising the defect"
    )
    assert all(f.floor >= 0.5 for f in report.folds)
    assert report.branch == "raw"
    assert np.allclose(out, raw_oos), "a degenerate map must not reach the output"
    assert "floor" in report.reason


def test_the_floor_threshold_is_one_half_and_is_a_named_constant() -> None:
    """Not a magic 0.5 inline: the value is the defect's measured coordinate."""
    assert DEGENERATE_FLOOR == 0.50


def test_calibration_that_collapses_the_output_is_refused() -> None:
    """Second guard: distinct values, not just floors.

    A map can keep every floor safely below one half and still squeeze the output
    into a single value. That happens when the labels run counter to the raw
    probabilities but stay below the prior of one half: isotonic fits a flat map
    at the prior, every floor check passes, and the result is a constant.

    This is a real second fault, not a hypothetical one — it is why refusing on
    floors alone is not enough.
    """
    n_train, n_oos = 900, 400
    y = np.zeros(n_train, dtype=int)
    raw_train = np.zeros(n_train)
    for _, cal in _contiguous_folds(n_train, 3):
        idx = np.arange(cal[0], cal[-1] + 1)
        raw_train[idx] = np.linspace(0.05, 0.95, len(idx))
        # 40% up, still at the low end of raw: a flat map at 0.40.
        y[idx] = (np.linspace(0, 1, len(idx)) < 0.40).astype(int)
    raw_oos = np.clip(0.5 + np.linspace(-0.2, 0.2, n_oos), 0.01, 0.99)

    out, report = calibrate_temporally(raw_train, y, raw_oos, cv=3)
    assert report.folds, "no fold produced a map"
    assert not report.any_degenerate_fold, (
        "this scenario must NOT trip the floor guard, otherwise it is not testing the "
        "distinctness guard at all"
    )
    assert report.branch == "raw"
    assert "collapsed" in report.reason, f"the distinctness guard did not fire: {report.reason}"
    assert np.allclose(out, raw_oos)
    assert len(np.unique(np.round(out, 6))) >= MIN_DISTINCT


def test_ab_baseline_routes_its_probabilities_through_the_calibration() -> None:
    """A source guard, because the report-based test cannot see a code bypass.

    The report test above reads a committed artifact. If `ab_baseline` stopped
    calling `calibrate_temporally`, that artifact would simply go stale and the
    test would keep passing on numbers nothing produces any more.
    """
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "ml" / "ab_baseline.py").read_text()
    assert "calibrate_temporally(" in source, (
        "ab_baseline no longer calls the temporal calibrator; the shipped model's degeneracy "
        "came from bypassing exactly this step"
    )
    assert "ml_proba, calibration = calibrate_temporally(" in source, (
        "the calibrator's returned probabilities must be what the metrics use — calling it for "
        "the report while predicting from raw probabilities would record the branch it did not take"
    )
    # Comments only: the docstring above the fix QUOTES the old construction to
    # explain what was wrong with it, and a plain substring search matches that
    # quotation. That is the fifth time this register has been tripped by a guard
    # reading an explanation instead of code, so strip comments before matching.
    code = "\n".join(
        line.split("#", 1)[0] for line in source.splitlines() if not line.lstrip().startswith("#")
    )
    assert 'CalibratedClassifierCV(base, method="isotonic"' not in code, (
        "the construction that produced the collapse is back in ab_baseline (as code, not as a "
        "comment explaining why it was removed)"
    )


def test_a_single_class_calibration_slice_is_reported_not_averaged() -> None:
    """Fitting a map on one class is impossible; say so instead of emitting NaN."""
    n_train, n_oos = 600, 200
    y = np.zeros(n_train, dtype=int)
    y[: n_train // 3] = 1  # only the first block has both classes
    raw_train = _noise(n_train, seed=5)
    raw_oos = _noise(n_oos, seed=6)

    out, report = calibrate_temporally(raw_train, y, raw_oos, cv=3)
    assert report.branch == "raw"
    assert np.isfinite(out).all(), "the returned vector must always be usable"


# ---------------------------------------------------------------------------
# The outcome: the pipeline now emits an actual classifier
# ---------------------------------------------------------------------------


def test_the_repaired_pipeline_is_no_longer_constant() -> None:
    """The measured outcome of this change, as a regression guard.

    On the frozen artifact the ML arm went from 97.4% up-share with 18 distinct
    values to 55.3% with 756 distinct values. The report is read rather than
    recomputed: a test that retrained here would take minutes and would be
    deleted by whoever is waiting on the suite.
    """
    import json
    from pathlib import Path

    report_path = Path(__file__).resolve().parents[2] / "ml" / "saved_models" / "ab_baseline_report.json"
    if not report_path.exists():
        pytest.skip("no A/B report committed")
    report = json.loads(report_path.read_text())

    health = report.get("prediction_health")
    assert health, "the A/B report no longer carries prediction health"
    assert health.get("healthy") is True, (
        f"the ML arm is degenerate again: {health.get('summary')}. The guard in "
        "ml/temporal_calibration.py exists to prevent exactly this — check that ab_baseline "
        "still routes its probabilities through calibrate_temporally."
    )
    assert health.get("up_share", 1.0) <= 0.85
    assert health.get("distinct", 0) >= MIN_DISTINCT


def test_a_healthy_vector_passes_the_same_check_the_guard_uses() -> None:
    """`check_probabilities` and the guard must agree on what 'healthy' means."""
    healthy = _noise(500, seed=7)
    assert check_probabilities(healthy).healthy, (
        "a varied probability vector around one half must read as healthy; if the threshold "
        "moved, the guard and the health check have drifted apart"
    )
    constant = np.full(500, 0.97)
    assert not check_probabilities(constant).healthy
