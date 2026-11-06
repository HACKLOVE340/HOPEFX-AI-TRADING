# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Every divergence reaches its handlers, not just the first one per minute.

`on_divergence` documents its contract in one line — "Register a callback
invoked on **every** divergence event" — and `_emit` broke it. The handler
loop lived *inside* the alert-cooldown branch, so a subscriber received at
most one event per `_ALERT_COOLDOWN_S` window and every divergence in
between was silently dropped on the floor between the counter and the
subscriber.

The cooldown was never wrong. It exists to stop a diverging feed from
flooding the log at tick rate, and it still does that. What is wrong is
that rate-limiting a log line also rate-limited delivery, when the two
have nothing to do with each other: a log is for a human reading now, a
handler is for code that has to act on each event.

The counters, the ring buffer and the Prometheus series were all outside
the branch, which is what made this hard to see — every number looked
right while subscribers missed most of the events they existed for.

Note the second-order shape of the defect: one comparison can emit four
events (price, spread, latency, stale) in the same instant, so even on the
comparison that won the cooldown lottery, the later three were dropped.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import shadow.data_validator as dv
from shadow.data_validator import ShadowDataValidator


def _tick(mid: float, spread: float = 0.5, ts=None):
    return SimpleNamespace(mid=mid, bid=mid - spread / 2, ask=mid + spread / 2, spread=spread, timestamp=ts)


@pytest.fixture
def clock(monkeypatch):
    """A controllable time.time(). Returns the dict; set [\"now\"] to move time."""
    import time as _time

    state = {"now": _time.time()}
    monkeypatch.setattr(dv.time, "time", lambda: state["now"])
    return state


def _compare(v: ShadowDataValidator, prod_mid: float, shadow_mid: float, **kw):
    """Push one production tick and one shadow tick.

    Both `on_*_tick` methods end with a comparison, and a comparison runs
    whenever *both* buffers hold a tick, so a single call here can produce
    two comparisons once the buffers are primed. The tests below therefore
    assert the invariant — delivery matches the counter — rather than a fixed
    number of events, so the count of comparisons is not itself under test.
    """
    v.on_production_tick(_tick(prod_mid, **kw))
    v.on_shadow_tick(_tick(shadow_mid, **kw))


def test_every_counted_divergence_reaches_the_handler(clock):
    """Delivery must keep up with the counter, cooldown or no cooldown."""
    v = ShadowDataValidator()
    seen: list = []
    v.on_divergence(seen.append)

    _compare(v, 2000.0, 2100.0)
    clock["now"] += 1.0
    _compare(v, 2000.0, 2100.0)

    assert v._total_diverge >= 2, "several comparisons ran"
    assert len(seen) == v._total_diverge, "and every counted event was delivered"


def test_a_diverging_feed_does_not_go_quiet_after_the_first_event(clock):
    """The shape that matters in production: sustained divergence.

    A feed that is genuinely broken diverges on every comparison. Under the
    defect the handler saw the first one and then nothing for a minute, which
    is precisely the opposite of what a monitor needs.
    """
    v = ShadowDataValidator()
    seen: list = []
    v.on_divergence(seen.append)

    for _ in range(5):
        _compare(v, 2000.0, 2100.0)
        clock["now"] += 0.2

    assert v._total_diverge >= 5
    assert len(seen) == v._total_diverge, "a monitor must not go blind during a sustained divergence"


def test_every_divergence_type_from_one_comparison_reaches_the_handler(clock):
    """One comparison can emit four events; all four must be delivered.

    Price, spread, latency and staleness are checked in a single pass, so
    under the defect the first event won the cooldown and the other three
    were dropped even on the comparison that did alert.
    """
    v = ShadowDataValidator()
    seen: list = []
    v.on_divergence(seen.append)

    v.on_production_tick(_tick(2000.0, spread=0.5))
    v.on_shadow_tick(_tick(2100.0, spread=50.0))
    # Now let 40 s pass with no shadow tick, then compare again. Price gap
    # 100/2000 = 500 bps; spread gap |0.5-50|/2000 = 247.5 bps; 40 s between
    # the two arrival times; the shadow feed is 40 s stale. All four checks
    # fire inside this one comparison.
    clock["now"] += 40.0
    v.on_production_tick(_tick(2000.0, spread=0.5))

    types = [e.divergence_type for e in seen]
    assert set(types) >= {"price", "spread", "latency", "stale"}, (
        f"all four checks fired in one comparison; handler saw {types}"
    )
    assert len(seen) == v._total_diverge, "and nothing was dropped on the way"


def test_the_log_cooldown_still_holds(clock, caplog):
    """Control: the repair does not turn the log into a firehose.

    The cooldown was there for a reason. De-duplicating a log line is right;
    de-duplicating delivery is not. This test holds the surviving half honest.
    """
    v = ShadowDataValidator()
    seen: list = []
    v.on_divergence(seen.append)

    with caplog.at_level("WARNING", logger="shadow.data_validator"):
        for _ in range(5):
            _compare(v, 2000.0, 2100.0)
            clock["now"] += 0.2

    warnings = [r for r in caplog.records if "SHADOW DIVERGENCE" in r.getMessage()]
    assert len(warnings) == 1, "the log is rate-limited to one line per cooldown window"
    assert len(seen) == v._total_diverge > 1, "while delivery is not"


def test_the_counters_and_buffer_are_unaffected_by_the_repair(clock):
    """Control: recording was already outside the cooldown and must stay so."""
    v = ShadowDataValidator()
    v.on_divergence(lambda _event: None)

    for _ in range(3):
        _compare(v, 2000.0, 2100.0)
        clock["now"] += 0.2

    assert v._total_diverge >= 3
    assert len(v._divergences) == v._total_diverge
    assert v.health()["total_divergences"] == v._total_diverge


def test_the_refusal_comes_from_the_repair(clock):
    """Rule 1: put the handler loop back inside the cooldown and it goes quiet.

    This is the defect, restated as a test — the counters still count, so the
    only visible symptom is a subscriber that stops receiving.
    """
    v = ShadowDataValidator()
    seen: list = []
    v.on_divergence(seen.append)

    def _emit_with_the_defect(event):
        """The pre-repair shape: handlers only inside the cooldown branch."""
        v._total_diverge += 1
        now = dv.time.time()
        if now - v._last_alert_ts >= dv._ALERT_COOLDOWN_S:
            v._last_alert_ts = now
            for handler in v._handlers:
                handler(event)

    for _ in range(5):
        _compare_with(v, _emit_with_the_defect)
        clock["now"] += 0.2

    assert v._total_diverge >= 5, "the counter saw them all — the numbers look fine"
    assert len(seen) == 1, "but the handler was told about one of them"


def _compare_with(v: ShadowDataValidator, emit):
    """Run one comparison with `_emit` replaced by `emit`."""
    original = v._emit
    v.__dict__["_emit"] = emit
    try:
        v.on_production_tick(_tick(2000.0))
        v.on_shadow_tick(_tick(2100.0))
    finally:
        v.__dict__["_emit"] = original
