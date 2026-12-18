"""A present non-finite timestamp cannot establish tick freshness."""

import time

import pytest

from risk.lookahead_guard import LiveTradingGuard, LookAheadBiasError


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), "nan", "inf", "-inf"])
def test_strict_guard_rejects_nonfinite_timestamp_and_records_it(value):
    guard = LiveTradingGuard(strict=True)
    with pytest.raises(LookAheadBiasError, match="Invalid tick timestamp"):
        guard.validate_tick({"timestamp": value, "price": 2000.0}, symbol="XAUUSD")
    assert [v["kind"] for v in guard.get_violations()] == ["invalid_timestamp"]
    assert guard.get_violations()[0]["symbol"] == "XAUUSD"


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_non_strict_records_invalid_timestamp_and_still_checks_price(value):
    guard = LiveTradingGuard(strict=False)
    guard.validate_tick({"timestamp": value, "price": float("nan")})
    assert [v["kind"] for v in guard.get_violations()] == ["invalid_timestamp", "invalid_price"]


def test_normal_timestamp_still_passes():
    guard = LiveTradingGuard()
    guard.validate_tick({"timestamp": time.time(), "price": 2000.0})
    assert not guard.get_violations()
