"""Research probabilities must never quietly retain non-finite scores."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from scripts.research.a0_direction_research2 import sigmoid


def test_sigmoid_refuses_nonfinite_scores() -> None:
    with pytest.raises(ValueError, match="finite scores"):
        sigmoid(pd.Series([0.2, np.nan]))


def test_sigmoid_keeps_finite_scores_in_probability_range() -> None:
    result = sigmoid(pd.Series([-100.0, 0.0, 100.0]))
    assert result.between(0.0, 1.0).all()
    assert result.iloc[0] < result.iloc[1] < result.iloc[2]
