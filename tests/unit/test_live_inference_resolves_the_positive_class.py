"""The live predictor must read P(class 1) from the fitted classes_, not column 1.

The 2026-10-10 AI concerns audit reported that ml/live_inference.py always indexed
column 1. Measured 2026-10-21: the code resolves labels.index(1), so reversed
classes_ read the right column, and a label set that is not {0, 1} is refused
(0.5), not scored. This test pins that behaviour.
"""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from ml import model_eligibility
from ml.feature_set import stamp_feature_set_version
from ml.live_inference import AdvancedModelPredictor


class _FakeClassifier:
    def __init__(self, classes, row):
        self.classes_ = np.array(classes)
        self._row = np.array([row], dtype=float)
        self.feature_names_in_ = np.array(["f"])
        stamp_feature_set_version(self)

    def predict_proba(self, X):
        return self._row


@pytest.fixture
def eligible(monkeypatch):
    monkeypatch.setattr(
        model_eligibility,
        "active_model_eligibility",
        lambda *a, **k: SimpleNamespace(allowed=True, model="stub", code="ok", reason=""),
    )


def _score(classes, row):
    predictor = AdvancedModelPredictor(model_path=None)
    predictor._model = _FakeClassifier(classes, row)
    predictor._load = lambda: True
    predictor._build_features = lambda *a, **k: pd.DataFrame({"f": [1.0]})
    index = pd.date_range("2026-01-01", periods=300, freq="h")
    frame = pd.DataFrame(dict.fromkeys(["open", "high", "low", "close", "volume"], 1.0), index=index)
    return predictor.predict_proba(frame, symbol="XAUUSD")


def test_ordinary_label_order_reads_the_positive_column(eligible):
    assert _score([0, 1], [0.2, 0.8]) == pytest.approx(0.8)


def test_reversed_label_order_still_reads_class_one(eligible):
    # classes_ == [1, 0]: column 0 is P(1), so 0.8 is the positive probability.
    assert _score([1, 0], [0.8, 0.2]) == pytest.approx(0.8)


def test_a_label_set_other_than_zero_one_is_refused_not_scored(eligible):
    # Neutral 0.5 is the refusal value; the label set is not scored.
    assert _score([-1, 1], [0.3, 0.7]) == pytest.approx(0.5)
