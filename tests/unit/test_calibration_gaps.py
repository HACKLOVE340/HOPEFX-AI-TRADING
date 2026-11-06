"""Confidence calibration: the read-only `gaps()` query and the research watcher.

Thresholds are the owner's (2026-10-23): a 0.10 gap across at least 50 resolved
predictions in one confidence band.
"""

from __future__ import annotations

import pytest

from ai.awareness import watchers
from ai.core import calibration


@pytest.fixture(autouse=True)
def _fresh():
    calibration.reset_for_testing()
    watchers.reset_for_testing()
    yield
    calibration.reset_for_testing()
    watchers.reset_for_testing()


def _resolve_band(agent: str, stated: float, n: int, correct: int) -> None:
    for i in range(n):
        key = f"{agent}-{stated}-{i}"
        calibration.record(agent, key=key, stated=stated)
        calibration.resolve(agent, key=key, correct=i < correct)


def test_no_history_flags_nothing():
    assert calibration.gaps() == []


def test_overconfident_band_with_enough_evidence_is_flagged():
    _resolve_band("analyst", 0.9, n=50, correct=30)  # said 90%, right 60%
    flagged = calibration.gaps(min_resolved=50, min_gap=0.10)
    assert len(flagged) == 1
    g = flagged[0]
    assert g["agent"] == "analyst" and g["stated"] == 0.9
    assert g["observed"] == 0.6 and g["gap"] == -0.3 and g["resolved"] == 50


def test_forty_nine_resolved_is_not_enough():
    _resolve_band("analyst", 0.9, n=49, correct=20)
    assert calibration.gaps(min_resolved=50, min_gap=0.10) == []


def test_a_gap_under_the_threshold_is_not_flagged():
    _resolve_band("steady", 0.5, n=50, correct=29)  # 0.58 observed, gap 0.08 is under 0.10
    assert calibration.gaps(min_resolved=50, min_gap=0.10) == []


def test_an_unresolved_prediction_is_not_counted():
    for i in range(60):
        calibration.record("open", key=f"o{i}", stated=0.9)
    assert calibration.gaps(min_resolved=1, min_gap=0.0) == []


def test_watcher_raises_a_research_observation_for_a_flagged_band():
    _resolve_band("analyst", 0.9, n=50, correct=30)
    obs = watchers._watch_confidence_calibration()
    assert obs is not None
    assert obs.department == "research_intelligence"
    assert obs.trigger == "confidence calibration"
    assert obs.severity == "warning"
    assert "overconfident" in obs.summary
    assert obs.detail["count"] == 1


def test_watcher_is_silent_when_nothing_is_flagged():
    assert watchers._watch_confidence_calibration() is None


def test_the_watcher_is_registered_for_research():
    watchers.install_default_watchers()
    assert ("research_intelligence", "confidence calibration") in watchers.registered()
