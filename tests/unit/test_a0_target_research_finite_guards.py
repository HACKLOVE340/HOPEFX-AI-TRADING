"""Research targets must preserve unknown outcomes and reject invalid inputs."""

import numpy as np
import pandas as pd
import pytest

from scripts.research.a0_target_research import build_features, fwd_log_return, fwd_realised_vol, walk_forward


@pytest.mark.unit
def test_research_rejects_missing_or_nonpositive_close_before_log():
    index = pd.date_range("2022-01-01", periods=300, freq="D")
    close = pd.Series(np.linspace(1800.0, 2000.0, len(index)), index=index)
    for invalid in (float("nan"), 0.0, -1.0, float("inf")):
        bad = close.copy()
        bad.iloc[30] = invalid
        with pytest.raises(ValueError, match="finite and strictly positive"):
            build_features(bad)
        with pytest.raises(ValueError, match="finite and strictly positive"):
            fwd_realised_vol(bad, 5)


@pytest.mark.unit
def test_research_features_exclude_warmup_and_forward_targets_keep_unknown_future():
    index = pd.date_range("2022-01-01", periods=360, freq="D")
    close = pd.Series(1800 + np.arange(len(index)) * 0.7 + np.sin(np.arange(len(index))), index=index)
    features = build_features(close)
    assert features.index.min() >= index[252]
    assert np.isfinite(features.to_numpy()).all()
    assert features.loc[index[300], "ret_20"] == pytest.approx(np.log(close.iloc[300] / close.iloc[280]))
    forward = fwd_log_return(close, 5)
    realised = fwd_realised_vol(close, 5)
    assert forward.iloc[-5:].isna().all()
    assert realised.iloc[-5:].isna().all()
    expected = np.log(np.sqrt(np.mean(np.diff(np.log(close.iloc[100:106])) ** 2)) + 1e-6)
    assert realised.iloc[100] == pytest.approx(expected)


@pytest.mark.unit
def test_walk_forward_fails_when_no_oos_folds_have_predictions():
    index = pd.date_range("2022-01-01", periods=20, freq="D")
    x = pd.DataFrame({"feature": np.arange(20, dtype=float)}, index=index)
    y = pd.Series(np.arange(20, dtype=float), index=index)
    with pytest.raises(ValueError, match="No out-of-sample folds"):
        walk_forward(x, y, 1, index[-1] + pd.Timedelta(days=1), lambda: None, "reg")
