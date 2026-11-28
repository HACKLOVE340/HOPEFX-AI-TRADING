"""A tick with no usable timestamp is not "fresh".

Defect (reproduced by running it): ``MarketDataValidator.validate_tick`` did
``checks_passed += 1`` in the branch where the timestamp was missing or
unparsable, so a tick carrying no time at all passed the freshness check and was
``is_valid=True``; a future-dated tick passed too (negative age is never greater
than the limit).  Freshness cannot be established without a time.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from market_data.validation import DataQualityIssue, MarketDataValidator


def _tick(**over) -> dict:
    t = {"timestamp": datetime.now(UTC), "price": 1980.0, "bid": 1979.9, "ask": 1980.1, "volume": 100.0}
    t.update(over)
    return t


def _types(result) -> list[str]:
    return [i["type"] for i in result.issues]


@pytest.mark.parametrize("bad", [None, "", "garbage", "2026-13-45T99:99", [], {}, float("nan"), float("inf"), True])
def test_missing_or_unparsable_timestamp_is_not_valid(bad):
    v = MarketDataValidator()
    result = v.validate_tick(_tick(timestamp=bad), "XAUUSD")
    assert result.is_valid is False
    assert result.rejection_reason is not None
    assert DataQualityIssue.MISSING_FIELDS.value in _types(result)


def test_tick_with_no_timestamp_key_at_all_is_not_valid():
    t = _tick()
    del t["timestamp"]
    result = MarketDataValidator().validate_tick(t, "XAUUSD")
    assert result.is_valid is False


def test_missing_timestamp_does_not_update_reference_price_or_last_valid():
    v = MarketDataValidator()
    v.validate_tick(_tick(timestamp=None, price=1234.0), "XAUUSD")
    assert "XAUUSD" not in v.reference_prices
    assert "XAUUSD" not in v.last_valid_data


def test_missing_timestamp_is_counted_as_a_rejection():
    v = MarketDataValidator()
    v.validate_tick(_tick(timestamp=None), "XAUUSD")
    assert v._rejection_counts[DataQualityIssue.MISSING_FIELDS.value] >= 1


def test_future_timestamp_is_not_valid():
    v = MarketDataValidator()
    result = v.validate_tick(_tick(timestamp=datetime.now(UTC) + timedelta(hours=1)), "XAUUSD")
    assert result.is_valid is False
    assert DataQualityIssue.FUTURE_TIMESTAMP.value in _types(result)


def test_unix_future_timestamp_is_not_valid():
    ts = (datetime.now(UTC) + timedelta(minutes=10)).timestamp()
    assert MarketDataValidator().validate_tick(_tick(timestamp=ts), "XAUUSD").is_valid is False


def test_validate_tick_never_raises_on_hostile_timestamps():
    v = MarketDataValidator()
    for bad in (float("nan"), 1e30, -1e30, "x" * 10_000, object()):
        assert v.validate_tick(_tick(timestamp=bad), "XAUUSD").is_valid is False


# ── positive controls ─────────────────────────────────────────────────────────


def test_fresh_datetime_timestamp_still_passes():
    result = MarketDataValidator().validate_tick(_tick(), "XAUUSD")
    assert result.is_valid is True
    # (a weekend run adds the unrelated low-severity OUTSIDE_HOURS issue)
    freshness = {
        DataQualityIssue.STALE_DATA.value,
        DataQualityIssue.MISSING_FIELDS.value,
        DataQualityIssue.FUTURE_TIMESTAMP.value,
    }
    assert freshness.isdisjoint(_types(result))


def test_fresh_unix_and_iso_timestamps_still_pass():
    now = datetime.now(UTC)
    v = MarketDataValidator()
    assert v.validate_tick(_tick(timestamp=now.timestamp()), "XAUUSD").is_valid is True
    assert v.validate_tick(_tick(timestamp=now.isoformat()), "XAUUSD").is_valid is True
    assert v.validate_tick(_tick(timestamp=now.isoformat().replace("+00:00", "Z")), "XAUUSD").is_valid is True


def test_small_clock_skew_into_the_future_is_tolerated():
    ts = datetime.now(UTC) + timedelta(seconds=1)
    assert MarketDataValidator().validate_tick(_tick(timestamp=ts), "XAUUSD").is_valid is True


def test_stale_timestamp_still_flagged_as_stale():
    v = MarketDataValidator(max_staleness_seconds=1)
    result = v.validate_tick(_tick(timestamp=datetime.now(UTC) - timedelta(seconds=30)), "XAUUSD")
    assert DataQualityIssue.STALE_DATA.value in _types(result)
