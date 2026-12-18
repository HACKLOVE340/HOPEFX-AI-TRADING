"""Invalid timestamps must not look like verified historical features."""

from datetime import datetime, timezone

import pandas as pd
import pytest

from risk.lookahead_guard import FeatureTimestampGuard, LookAheadBiasError


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), pd.NaT, None, True, "invalid"])
@pytest.mark.parametrize("bad_field", ["features_ts", "decision_ts"])
def test_invalid_feature_or_decision_timestamp_is_recorded_and_refused(bad, bad_field):
    guard = FeatureTimestampGuard(strict=True)
    values = {"features_ts": 100.0, "decision_ts": 101.0}
    values[bad_field] = bad
    with pytest.raises(LookAheadBiasError, match="Invalid feature or decision timestamp"):
        guard.validate(**values, context="test")
    assert len(guard.get_violations()) == 1
    assert guard.get_violations()[0]["context"] == "test"


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), pd.NaT, None, True, "invalid"])
def test_non_strict_guard_records_invalid_timestamp(bad):
    guard = FeatureTimestampGuard(strict=False)
    guard.validate(features_ts=bad, decision_ts=101.0)
    assert len(guard.get_violations()) == 1


def test_valid_timestamps_remain_supported():
    guard = FeatureTimestampGuard()
    guard.validate(datetime(2024, 1, 1, tzinfo=timezone.utc), datetime(2024, 1, 2, tzinfo=timezone.utc))
    guard.validate(100.0, 101.0)
    assert not guard.get_violations()
