"""predict_proba never returns a neutral 0.5 for a row no regime model scored.

The probability array starts as NaN. A row whose regime label has no model
stays NaN, and the call raises instead of handing back 0.5 as if it were a
measured probability.
"""

from __future__ import annotations

from unittest import mock

import numpy as np
import pandas as pd
import pytest

import ml.regime_conditional as rc


def _unfitted_shell() -> rc.RegimeConditionalModel:
    model = rc.RegimeConditionalModel.__new__(rc.RegimeConditionalModel)
    model._is_fitted = True
    model.hurst_col = "regime_hurst"
    model.adx_col = "regime_adx"
    model._regime_models = {}
    model._global_model = None
    return model


def test_row_with_no_model_refuses_instead_of_returning_neutral():
    model = _unfitted_shell()
    X = pd.DataFrame({"regime_hurst": [0.5, 0.5], "regime_adx": [0.1, 0.1]})
    unknown_label = pd.Series([99, 99], index=X.index)
    with mock.patch.object(rc, "detect_regime_labels", return_value=unknown_label):
        with pytest.raises(RuntimeError, match="refusing to return unmeasured rows"):
            model.predict_proba(X)


def test_scored_rows_are_returned_without_neutral_fill():
    model = _unfitted_shell()

    class _Constant:
        def predict_proba(self, frame):
            return np.tile([0.3, 0.7], (len(frame), 1))

    X = pd.DataFrame({"regime_hurst": [0.6, 0.6], "regime_adx": [0.4, 0.4]})
    labels = pd.Series([rc.REGIME_TRENDING, rc.REGIME_TRENDING], index=X.index)
    model._regime_models = {rc.REGIME_TRENDING: _Constant()}
    with mock.patch.object(rc, "detect_regime_labels", return_value=labels):
        proba = model.predict_proba(X)
    assert np.allclose(proba, [[0.3, 0.7], [0.3, 0.7]])
