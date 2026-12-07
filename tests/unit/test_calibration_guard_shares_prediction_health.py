# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The calibration guard refuses what Gate M's health check refuses.

The real case, measured 2026-11-30 on Gate M's development window (OOS
2021-03-02..2024-07-09, frozen XAUUSD CSV, horizon 5). Every fold floor was 0.0
and the output kept exactly 10 distinct values, so the guard passed it (its
distinct check is ``< 10``). But 99.7% of the calibrated output was "up", which
``ml.prediction_health.check_probabilities`` rejects. The raw vector had 756
distinct values and was 66.5% "up". The fixture holds the guard's real inputs.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from ml.prediction_health import check_probabilities
from ml.temporal_calibration import calibrate_temporally

pytestmark = [pytest.mark.unit]

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "gate_m_dev_calibration_case.npz"


def _case() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    d = np.load(FIXTURE)
    return d["raw_train"], d["y_train"], d["raw_oos"]


def test_the_fixture_is_the_real_degenerate_case() -> None:
    # Positive control: without the guard's verdict, the map's output fails health.
    from ml import temporal_calibration as tc

    raw_train, y, raw_oos = _case()
    maps = [tc._isotonic_map(y[c], raw_train[c]) for _, c in tc._contiguous_folds(len(raw_train), 3)]
    calibrated = np.mean([np.interp(raw_oos, x, yy) for x, yy in maps], axis=0)
    assert not check_probabilities(calibrated).healthy
    assert check_probabilities(raw_oos).healthy


def test_the_guard_refuses_an_output_prediction_health_rejects() -> None:
    raw_train, y, raw_oos = _case()
    out, report = calibrate_temporally(raw_train, y, raw_oos, cv=3)
    assert report.branch == "raw", report.summary()
    assert "prediction health" in report.reason
    assert check_probabilities(out).healthy
    np.testing.assert_array_equal(out, raw_oos)


def test_the_guard_reads_prediction_healths_own_criteria() -> None:
    import ml.temporal_calibration as tc

    assert tc.check_probabilities is check_probabilities
