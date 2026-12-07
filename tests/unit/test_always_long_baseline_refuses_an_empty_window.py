"""A window too short for one forward return has no baseline; it must not report NaN and Sharpe 0.

`scripts/measure_always_long_baseline.py::always_long` took the mean, std and
win rate of an empty series: NaN, NaN, NaN, and `sharpe` fell through to 0.0
because `NaN > 0` is False -- a measured-looking "zero edge" from no data.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pandas as pd
import pytest

pytestmark = pytest.mark.unit

_SPEC = importlib.util.spec_from_file_location(
    "measure_always_long_baseline",
    Path(__file__).resolve().parents[2] / "scripts" / "measure_always_long_baseline.py",
)
mod = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mod)


def test_an_empty_window_is_refused():
    frame = pd.DataFrame({"close": [100.0, 101.0, 102.0]})
    with pytest.raises(ValueError, match="no forward return"):
        mod.always_long(frame, horizon=5, cost_bps_per_side=1.0)


def test_a_real_window_is_measured():
    frame = pd.DataFrame({"close": [100.0 + i for i in range(20)]})
    out = mod.always_long(frame, horizon=5, cost_bps_per_side=1.0)
    assert out["n_entries"] == 15 and out["win_rate"] == 1.0
