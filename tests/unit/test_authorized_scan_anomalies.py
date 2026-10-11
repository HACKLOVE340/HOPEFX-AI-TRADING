# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
# All modifications must be shared under the same license.
# No commercial use without explicit permission.
"""Tests for security/authorized_scan/anomalies.py — defensive detection.

The detectors are pure functions over rows, so the interesting cases are
synthetic: a series with a planted spike, a window with a planted burst. Each
detection is paired with an injection that removes the threshold it depends on,
showing the anomaly came from the rule and not from the data happening to look
odd.
"""

from __future__ import annotations

import pytest

from security.authorized_scan import anomalies

pytestmark = pytest.mark.unit


def _ticks(mids: list[float], *, base_ns: int = 1_700_000_000_000_000_000) -> list[dict]:
    """Tick-store-shaped rows, newest first."""
    return [
        {"ts_ns": base_ns + index * 1_000_000, "mid": mid, "bid": mid, "ask": mid, "spread": 0.0}
        for index, mid in enumerate(reversed(mids))
    ]


def _flat_series(length: int = 40, *, value: float = 100.0) -> list[float]:
    """A quiet series: small alternating noise around a constant."""
    return [value + (0.01 if index % 2 else -0.01) for index in range(length)]


# ── Tick spikes ──────────────────────────────────────────────────────────────


def test_quiet_series_produces_no_anomalies():
    assert anomalies.tick_spikes(_ticks(_flat_series()), symbol="XAUUSD") == []


def test_planted_spike_is_detected():
    mids = _flat_series()
    mids[20] = 140.0  # a 40% jump in the middle of a quiet series
    found = anomalies.tick_spikes(_ticks(mids), symbol="XAUUSD")
    assert found, "a planted spike must be reported"
    assert found[0]["kind"] == "tick_price_spike"
    assert found[0]["symbol"] == "XAUUSD"
    assert found[0]["sigma"] > anomalies.SPIKE_SIGMA


def test_spike_detection_comes_from_the_sigma_threshold():
    """Injection: raise the threshold and the same spike is no longer flagged."""
    mids = _flat_series()
    mids[20] = 140.0
    assert anomalies.tick_spikes(_ticks(mids), symbol="XAUUSD"), "control: detected at default sigma"

    assert anomalies.tick_spikes(_ticks(mids), symbol="XAUUSD", sigma=1e9) == []


def test_short_series_is_not_measured_rather_than_guessed():
    """Too few ticks cannot characterise volatility; report nothing, do not guess."""
    assert anomalies.tick_spikes(_ticks([100.0, 101.0, 102.0]), symbol="XAUUSD") == []


def test_constant_series_does_not_report_a_spike_every_tick():
    """Zero volatility has no baseline; flagging it would fire on every tick."""
    assert anomalies.tick_spikes(_ticks([100.0] * 50), symbol="XAUUSD") == []


# ── Order bursts ─────────────────────────────────────────────────────────────


def test_order_burst_is_detected_per_account():
    rows = [{"user_id": "alice"}] * 60 + [{"user_id": "bob"}] * 3
    found = anomalies.order_bursts(rows)
    assert len(found) == 1
    assert found[0]["user_id"] == "alice"
    assert found[0]["orders_in_window"] == 60


def test_order_burst_detection_comes_from_the_threshold():
    """Injection: raise the threshold above the count and the burst disappears."""
    rows = [{"user_id": "alice"}] * 60
    assert anomalies.order_bursts(rows)
    assert anomalies.order_bursts(rows, threshold=10_000) == []


def test_unattributed_orders_are_still_counted():
    """An order with no user is not invisible; it is unattributed."""
    found = anomalies.order_bursts([{"user_id": None}] * 60)
    assert found and found[0]["user_id"] == "unattributed"


# ── Auth bursts ──────────────────────────────────────────────────────────────


def test_auth_burst_is_detected_per_address():
    rows = [{"ip_address": "203.0.113.9"}] * 25
    found = anomalies.auth_bursts(rows)
    assert found and found[0]["ip_address"] == "203.0.113.9"
    assert found[0]["severity"] == "high"


def test_auth_burst_detection_comes_from_the_threshold():
    rows = [{"ip_address": "203.0.113.9"}] * 25
    assert anomalies.auth_bursts(rows)
    assert anomalies.auth_bursts(rows, threshold=10_000) == []


# ── Symbol validation ────────────────────────────────────────────────────────


def test_invalid_symbols_are_rejected():
    for bad in ("XAUUSD; DROP TABLE", "../../etc/passwd", "a b", "x" * 40):
        with pytest.raises(anomalies.SymbolRejected):
            anomalies.validate_symbols([bad])


def test_valid_symbols_are_normalised():
    assert anomalies.validate_symbols(["xauusd", " XAUUSD "]) == ["XAUUSD", "XAUUSD"]


# ── Detect(): unmeasured is absent, not zero ─────────────────────────────────


def _boom(*args, **kwargs):
    raise RuntimeError("source down")


def test_unreachable_source_reports_unmeasured_not_clean():
    report = anomalies.detect(
        ["XAUUSD"],
        tick_provider=_boom,
        order_provider=_boom,
        audit_provider=_boom,
    )
    assert report["ticks"]["XAUUSD"]["status"] == "unmeasured"
    assert "source down" in report["ticks"]["XAUUSD"]["reason"]
    assert report["orders"]["status"] == "unmeasured"
    assert report["accounts"]["status"] == "unmeasured"
    assert set(anomalies.unmeasured_sections(report)) == {
        "ticks:XAUUSD",
        "orders",
        "accounts",
    }


def test_one_broken_section_does_not_hide_the_others():
    """Sections are independent: a dead tick store must not hide an order burst."""
    report = anomalies.detect(
        ["XAUUSD"],
        tick_provider=_boom,
        order_provider=lambda since, limit: [{"user_id": "alice"}] * 60,
        audit_provider=lambda since, limit: [],
    )
    assert report["ticks"]["XAUUSD"]["status"] == "unmeasured"
    assert report["orders"]["status"] == "measured"
    assert report["orders"]["anomalies"], "the burst is still reported"
    # No rows is a measurement, not a failure: the window was genuinely quiet.
    assert report["accounts"]["status"] == "measured"
    assert report["accounts"]["reason"] == "no rows in window"


def test_no_symbols_requested_says_so():
    report = anomalies.detect([], order_provider=lambda s, l: [], audit_provider=lambda s, l: [])
    assert report["ticks"]["status"] == "unmeasured"
    assert "no symbols requested" in report["ticks"]["reason"]


def test_end_to_end_report_counts():
    mids = _flat_series()
    mids[20] = 140.0
    report = anomalies.detect(
        ["XAUUSD"],
        tick_provider=lambda symbol, limit: _ticks(mids),
        order_provider=lambda since, limit: [{"user_id": "alice"}] * 60,
        audit_provider=lambda since, limit: [{"ip_address": "203.0.113.9"}] * 25,
    )
    # Four, not three: the planted jump produces two anomalous returns — one
    # going up into the spike and one coming back down out of it. A spike is an
    # edge in a return series, and an edge is two points wide.
    assert anomalies.count_anomalies(report) == 4
    assert anomalies.unmeasured_sections(report) == []
