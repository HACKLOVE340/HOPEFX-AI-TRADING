from __future__ import annotations

import pytest

from ml.leakage_safe_evaluation import EvaluationRefusal
from scripts.evaluate_leakage_safe import _required_positive_int


@pytest.mark.parametrize("value", [None, True, False, 0, -1, "60"])
def test_required_positive_int_rejects_missing_or_invalid_values(value: object) -> None:
    with pytest.raises(EvaluationRefusal, match="must be a positive integer"):
        _required_positive_int(value, field="bar_interval_seconds")


def test_required_positive_int_returns_valid_integer() -> None:
    assert _required_positive_int(60, field="bar_interval_seconds") == 60
