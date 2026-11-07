"""A brain the engine cannot count must be reported, not crashed on.

`brain/brain.py` and `brain/hopefx_brain.py` both define a class called
`HOPEFXBrain`, and only the second exposes a `stats` property. The engine is
handed whichever the startup factory injected, and it read `self._brain.stats`
unguarded in two places:

* in `stop()`, as the last log line — so every shutdown of a deployment running
  the other brain logged `Trading engine stop error: 'HOPEFXBrain' object has no
  attribute 'stats'`, describing a stop that had in fact succeeded and burying
  the message that would have reported a real failure;
* in `_get_status()`, where the same read turns a status snapshot into a 500.

The repair is two rules: read counters through a guard, and **never invent a
zero** — a brain that does not measure signals has that count *absent*, and the
log says so. These controls hold both halves, including the one that stops the
repair from becoming "delete the counter": a brain that does expose `stats` must
still have its numbers used.
"""

from __future__ import annotations

import logging

import pytest

pytestmark = pytest.mark.unit

engine_module = pytest.importorskip("hopefx_engine")


class _BrainWithoutCounters:
    """The shape of `brain/brain.py`'s HOPEFXBrain: history, no `stats`."""

    def __init__(self, history: list[dict] | None = None) -> None:
        self.decision_history = history or []
        self._running = False

    async def stop(self) -> None:  # pragma: no cover — the engine does not call it
        self._running = False


class _BrainWithCounters:
    """The shape of `brain/hopefx_brain.py`'s HOPEFXBrain: a `stats` property."""

    def __init__(self, stats: dict) -> None:
        self._stats = stats
        self.decisions: list[dict] = []

    @property
    def stats(self) -> dict:
        return dict(self._stats)

    def recent_decisions(self, n: int = 10) -> list[dict]:
        return self.decisions[-n:]


def _bare_engine(brain):
    """An engine with only what the methods under test touch.

    Constructed with `__new__` deliberately: the real constructor connects
    components, and this test is about how the engine *reads a brain*, not about
    how it is assembled.
    """
    engine = engine_module.HopeFXEngine.__new__(engine_module.HopeFXEngine)
    engine._brain = brain
    engine._bar_count = 0
    engine._trade_logger = None
    engine.broker_name = "paper"
    engine.trading_mode = "paper"
    return engine


# ── The guard ────────────────────────────────────────────────────────────────


def test_a_brain_without_counters_reads_as_absent_not_zero():
    engine = _bare_engine(_BrainWithoutCounters())

    assert engine._brain_stats() == {}
    assert engine._brain_counter("signal_count") is None, (
        "a brain that does not measure signals must not report a zero for them"
    )


def test_a_brain_with_counters_is_still_read():
    engine = _bare_engine(_BrainWithCounters({"signal_count": 7, "signal_rate": 0.5}))

    assert engine._brain_counter("signal_count") == 7
    assert engine._brain_stats()["signal_rate"] == 0.5


def test_a_missing_key_is_absence_and_a_boolean_is_not_a_count():
    engine = _bare_engine(_BrainWithCounters({"killed": True}))

    assert engine._brain_counter("signal_count") is None
    assert engine._brain_counter("killed") is None, (
        "`True` is not a count; reporting it as 1 would be an invented number"
    )


def test_no_brain_at_all_is_not_an_error():
    engine = _bare_engine(None)

    assert engine._brain_stats() == {}
    assert engine._brain_counter("signal_count") is None


# ── The status snapshot ──────────────────────────────────────────────────────


def test_the_status_snapshot_survives_a_brain_without_stats():
    engine = _bare_engine(_BrainWithoutCounters([{"action": "buy", "confidence": 0.7}]))

    status = engine._get_status()

    assert status["brain_signal_rate"] is None, "an unmeasured rate must be null, not 0"
    assert status["last_signal"] == {"direction": "buy", "confidence": 0.7}, (
        "the history-only brain's last decision must still be reported"
    )


def test_the_status_snapshot_uses_the_other_brain_api_when_present():
    brain = _BrainWithCounters({"signal_rate": 0.25})
    brain.decisions = [{"action": "sell", "confidence": 0.4}]
    engine = _bare_engine(brain)

    status = engine._get_status()

    assert status["brain_signal_rate"] == 0.25
    assert status["last_signal"] == {"direction": "sell", "confidence": 0.4}


# ── The stop line ────────────────────────────────────────────────────────────


def test_stopping_a_brain_that_cannot_be_counted_says_so_instead_of_raising(caplog):
    """The defect's own reproduction, as a control.

    `stop()` is exercised for real, because the failure was in its last line: the
    engine had already shut down and the AttributeError was reported as a stop
    failure.
    """
    import asyncio

    engine = _bare_engine(_BrainWithoutCounters())
    # `stop()` touches a handful of optional components; None is the "not
    # constructed" value each of them already handles.
    # The attributes `stop()` walks through, all "not constructed" (its own code
    # treats None and a falsy flag as absent).
    for attr in ("_heartbeat", "_streamer", "_broker", "_dl_orchestrator", "_trade_logger"):
        setattr(engine, attr, None)
    engine._running = False

    with caplog.at_level(logging.INFO, logger=engine_module.logger.name):
        asyncio.new_event_loop().run_until_complete(engine.stop())

    messages = [record.getMessage() for record in caplog.records]
    stopped = [m for m in messages if "HOPEFX Engine stopped" in m]
    assert stopped, f"the engine must still report that it stopped: {messages[-3:]}"
    assert "not measured" in stopped[0], f"an uncounted brain must be named as unmeasured: {stopped[0]}"
    assert not [m for m in messages if "stop error" in m.lower()], (
        "a stop that succeeded must not be logged as an error"
    )


def test_stopping_reports_the_count_when_the_brain_has_one(caplog):
    import asyncio

    engine = _bare_engine(_BrainWithCounters({"signal_count": 12}))
    # The attributes `stop()` walks through, all "not constructed" (its own code
    # treats None and a falsy flag as absent).
    for attr in ("_heartbeat", "_streamer", "_broker", "_dl_orchestrator", "_trade_logger"):
        setattr(engine, attr, None)
    engine._running = False

    with caplog.at_level(logging.INFO, logger=engine_module.logger.name):
        asyncio.new_event_loop().run_until_complete(engine.stop())

    stopped = [record.getMessage() for record in caplog.records if "HOPEFX Engine stopped" in record.getMessage()]
    assert stopped and "signals=12" in stopped[0], f"the count must be used when it exists: {stopped}"
