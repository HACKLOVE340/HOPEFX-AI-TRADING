# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""shadow.data_validator: production-vs-shadow feed comparison and divergence events.

Pure in-process logic: ticks are simple objects, wall-clock time is controlled
through monkeypatch so latency and staleness are deterministic.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import shadow.data_validator as dv
from shadow.data_validator import ShadowDataValidator, ShadowTickBuffer


def _tick(mid: float, spread: float = 0.5, ts=None):
    return SimpleNamespace(mid=mid, bid=mid - spread / 2, ask=mid + spread / 2, spread=spread, timestamp=ts)


@pytest.fixture
def clock(monkeypatch):
    """A controllable time.time(). Returns the dict; set ["now"] to move time."""
    import time as _time

    # Start from real time: divergence timestamps are datetime.now(UTC), so the
    # fake clock must agree with them for window-based queries.
    state = {"now": _time.time()}
    monkeypatch.setattr(dv.time, "time", lambda: state["now"])
    return state


def test_the_tick_buffer_keeps_only_the_newest_window():
    buf = ShadowTickBuffer(max_size=3)
    assert buf.latest is None and buf.count == 0
    for i in range(5):
        buf.push({"i": i})
    assert buf.count == 3
    assert [t["i"] for t in buf.ticks] == [2, 3, 4]
    assert buf.latest == {"i": 4}


@pytest.mark.asyncio
async def test_start_and_stop_toggle_the_started_flag():
    v = ShadowDataValidator()
    await v.start()
    assert v.health()["started"] is True
    await v.stop()
    assert v.health()["started"] is False


def test_no_comparison_until_both_feeds_have_a_tick(clock):
    v = ShadowDataValidator()
    seen = []
    v.on_divergence(seen.append)
    v.on_production_tick(_tick(2000.0))
    assert v._total_diverge == 0
    v.on_shadow_tick(_tick(2100.0))  # would diverge, but this is the first pair: it does compare
    assert v._total_diverge >= 1


def test_zero_or_negative_mids_are_never_compared(clock):
    v = ShadowDataValidator()
    v.on_production_tick(_tick(0.0))
    v.on_shadow_tick(_tick(2100.0))
    assert v._total_diverge == 0


def test_a_price_gap_beyond_the_threshold_is_a_price_divergence(clock):
    v = ShadowDataValidator()
    seen = []
    v.on_divergence(seen.append)
    v.on_production_tick(_tick(2000.0))
    v.on_shadow_tick(_tick(2000.0 * (1 + 25 / 10_000)))  # 25 bps > 20 bps default
    assert seen and seen[-1].divergence_type == "price"
    assert seen[-1].severity == "warn"
    assert seen[-1].gap_bps == pytest.approx(25.0, rel=1e-3)


def test_a_large_price_gap_is_critical(clock):
    v = ShadowDataValidator()
    seen = []
    v.on_divergence(seen.append)
    v.on_production_tick(_tick(2000.0))
    v.on_shadow_tick(_tick(2000.0 * (1 + 100 / 10_000)))  # 100 bps > 3 x 20
    assert seen[-1].divergence_type == "price"
    assert seen[-1].severity == "critical"


def test_a_spread_gap_beyond_the_threshold_is_a_spread_divergence(clock):
    v = ShadowDataValidator()
    seen = []
    v.on_divergence(seen.append)
    v.on_production_tick(_tick(2000.0, spread=0.5))
    v.on_shadow_tick(_tick(2000.0, spread=0.5 + 2000.0 * 40 / 10_000))  # 40 bps spread gap
    kinds = [e.divergence_type for e in seen]
    assert "spread" in kinds


def test_a_latency_gap_beyond_the_threshold_is_a_latency_divergence(clock):
    v = ShadowDataValidator()
    seen = []
    v.on_divergence(seen.append)
    v.on_production_tick(_tick(2000.0))
    clock["now"] += 1.0  # shadow arrives 1000 ms later (> 500 ms default)
    v.on_shadow_tick(_tick(2000.0))
    assert any(e.divergence_type == "latency" for e in seen)


def test_a_shadow_feed_gone_quiet_is_a_critical_stale_divergence(clock):
    v = ShadowDataValidator()
    seen = []
    v.on_divergence(seen.append)
    v.on_shadow_tick(_tick(2000.0))
    v.on_production_tick(_tick(2000.0))  # comparison happens now, shadow is fresh
    clock["now"] += 31.0  # shadow now older than 30 s
    v.on_production_tick(_tick(2000.0))
    # The 31 s gap also trips the latency check and starts the alert cooldown, so
    # the stale event is recorded but not re-alerted. Check the recorded events.
    stale = [e for e in v._divergences if e.divergence_type == "stale"]
    assert stale and stale[-1].severity == "critical"


def test_in_agreement_feeds_emit_nothing(clock):
    v = ShadowDataValidator()
    seen = []
    v.on_divergence(seen.append)
    v.on_production_tick(_tick(2000.0))
    v.on_shadow_tick(_tick(2000.0 + 0.1))  # ~0.5 bps
    assert seen == []
    assert v._total_diverge == 0


def test_every_divergence_is_recorded_and_delivered(clock):
    # This asserted `len(seen) == first` — handlers silent inside the 60 s
    # cooldown — until safety finding 2.8 was fixed. `on_divergence` promises
    # a callback "invoked on every divergence event", and the cooldown broke
    # that promise; it now rate-limits the log line only.
    v = ShadowDataValidator()
    seen = []
    v.on_divergence(seen.append)
    v.on_production_tick(_tick(2000.0))
    v.on_shadow_tick(_tick(2010.0))  # first divergence
    first = len(seen)
    assert first >= 1
    v.on_shadow_tick(_tick(2010.0))
    v.on_shadow_tick(_tick(2012.0))
    assert len(seen) > first  # inside the cooldown, delivery still continues
    assert len(seen) == v._total_diverge  # nothing counted is left undelivered
    clock["now"] += 61.0
    v.on_shadow_tick(_tick(2030.0))
    assert len(seen) == v._total_diverge  # and still, once the cooldown lapses


def test_a_failing_handler_does_not_stop_the_others(clock):
    v = ShadowDataValidator()
    good = []

    def bad(_event):
        raise RuntimeError("alert sink down")

    v.on_divergence(bad)
    v.on_divergence(good.append)
    v.on_production_tick(_tick(2000.0))
    v.on_shadow_tick(_tick(2010.0))
    assert good, "a broken handler must not block the rest"


def test_health_reports_counts_ages_and_the_recent_divergences(clock):
    v = ShadowDataValidator()
    empty = v.health()
    assert empty["prod_age_s"] is None and empty["shadow_age_s"] is None
    v.on_production_tick(_tick(2000.0))
    v.on_shadow_tick(_tick(2010.0))
    h = v.health()
    assert h["prod_ticks"] == 1 and h["shadow_ticks"] == 1
    assert h["total_divergences"] >= 1
    assert h["prod_age_s"] == pytest.approx(0.0, abs=1e-6)
    assert h["recent_divergences"][0]["type"] in {"price", "spread", "latency", "stale"}
    assert "ts" in h["recent_divergences"][0]


def test_the_divergence_rate_counts_events_inside_the_window(clock):
    v = ShadowDataValidator()
    v.on_production_tick(_tick(2000.0))
    v.on_shadow_tick(_tick(2010.0))
    recent = v._total_diverge
    assert recent >= 1
    # 300 s window -> events per minute
    assert v.get_divergence_rate(300.0) == pytest.approx(len(v._divergences) / 5.0)
    clock["now"] += 10_000.0  # everything has aged out of the window
    assert v.get_divergence_rate(300.0) == 0.0


def test_the_divergence_log_is_trimmed_so_it_cannot_grow_without_bound(clock):
    v = ShadowDataValidator()
    for _ in range(1005):
        v._emit(
            dv.DivergenceEvent(
                timestamp=dv.datetime.now(dv.UTC),
                divergence_type="price",
                production_val=1.0,
                shadow_val=1.0,
                gap_bps=0.0,
                symbol="XAU_USD",
                severity="warn",
            )
        )
    assert len(v._divergences) <= 1000
    assert v._total_diverge == 1005
