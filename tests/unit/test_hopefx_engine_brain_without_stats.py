# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""HopeFXEngine must not depend on the brain exposing `stats`.

Regression: startup_factories injects the canonical brain.brain.HOPEFXBrain into
the engine. That brain has no `stats` and no `recent_decisions()`. The engine's
status snapshot and stop path read both, so shutdown logged
"Trading engine stop error: 'HOPEFXBrain' object has no attribute 'stats'".
"""

from hopefx_engine import HopeFXEngine


class _CanonicalBrainWithoutStats:
    """Stands in for brain.brain.HOPEFXBrain: no stats, no recent_decisions."""


class _HelperBrain:
    @property
    def stats(self):
        return {"signal_count": 7, "signal_rate": 0.25}

    def recent_decisions(self, n=10):
        return [{"action": "buy", "confidence": 0.9}][:n]


def _engine(brain):
    engine = object.__new__(HopeFXEngine)
    engine._trade_logger = None
    engine._heartbeat = None
    engine._running = False
    engine._brain = brain
    engine.trading_mode = "paper"
    engine.broker_name = "paper"
    return engine


def test_status_does_not_raise_for_a_brain_without_stats():
    status = _engine(_CanonicalBrainWithoutStats())._get_status()
    # An unmeasured rate is null, not 0 — 0 would read as "measured, no
    # signals", which is a different operational state (see
    # test_the_engine_reports_a_brain_it_cannot_count).
    assert status["brain_signal_rate"] is None
    assert status["last_signal"] is None
    assert status["mode"] == "paper"


def test_status_reads_stats_when_the_brain_has_them():
    status = _engine(_HelperBrain())._get_status()
    assert status["brain_signal_rate"] == 0.25
    assert status["last_signal"] == {"direction": "buy", "confidence": 0.9}


def test_brain_stats_helper_tolerates_no_brain_and_no_stats():
    assert _engine(None)._brain_stats() == {}
    assert _engine(_CanonicalBrainWithoutStats())._brain_stats() == {}
    assert _engine(_HelperBrain())._brain_stats()["signal_count"] == 7
