"""Unit tests for charting/nuclear_ai_chart_engine.py.

The engine is the backend of the nuclear chart. ``app.py`` mounts it and
``api/nuclear.py`` reads and writes it on the live path. Before this file it had
no test of its own. These tests pin the behaviour that the routes depend on,
and they avoid live services: every lazy component getter is replaced with a fake
or None, so nothing reaches a broker, a database, or the network.
"""

from __future__ import annotations

import asyncio

import pytest

from charting import nuclear_ai_chart_engine as eng
from charting.nuclear_ai_chart_engine import (
    MAX_EQUITY_PTS,
    NUCLEAR_ALERT_SEVERITY,
    NuclearAIChartEngine,
    get_chart_engine,
)


@pytest.fixture(autouse=True)
def _no_live_components(monkeypatch):
    """Keep every lazy component getter off the real dependencies."""
    monkeypatch.setattr(eng, "_get_wordmap_scorer", lambda: None)
    monkeypatch.setattr(eng, "_get_data_orchestrator", lambda: None)
    monkeypatch.setattr(eng, "_get_nuclear_supervisor", lambda: None)
    monkeypatch.setattr(eng, "_get_risk_orchestrator", lambda: None)
    monkeypatch.setattr(eng, "_get_explainer", lambda: None)


class FakeScorer:
    """Stands in for the wordmap scorer. Returns a fixed severity."""

    def __init__(self, severity: int, action: str = "normal") -> None:
        self.severity = severity
        self.action = action
        self.calls: list[tuple[str, float, float]] = []

    def score_event(self, text: str, volatility: float, sentiment: float):
        self.calls.append((text, volatility, sentiment))
        # Same meta contract as news/nuclear_wordmap_scorer.py: a list of
        # {"term", "contribution"} dicts, not strings.
        meta = {
            "matched_terms": [
                {"term": "x", "category": "rates", "weight": 1.0, "count": 1, "contribution": 1.0},
            ],
            "category_scores": {"rates": 1.0},
            "confidence": 0.5,
            "vol_factor": 1.0,
            "sentiment_factor": 0.0,
        }
        return self.severity, self.action, float(self.severity), meta


# ── Singleton ────────────────────────────────────────────────────────────────


def test_get_chart_engine_returns_one_shared_instance(monkeypatch):
    monkeypatch.setattr(eng, "_engine_instance", None)
    first = get_chart_engine()
    assert isinstance(first, NuclearAIChartEngine)
    assert get_chart_engine() is first


# ── Callbacks ────────────────────────────────────────────────────────────────


def test_broadcast_reaches_every_registered_callback():
    engine = NuclearAIChartEngine()
    seen: list[str] = []
    engine.add_broadcast_callback(lambda s: seen.append("a"))
    engine.add_broadcast_callback(lambda s: seen.append("b"))
    engine._broadcast({"k": 1})
    assert seen == ["a", "b"]


def test_a_raising_callback_does_not_stop_the_others():
    engine = NuclearAIChartEngine()
    seen: list[str] = []

    def boom(_state: dict) -> None:
        raise RuntimeError("subscriber gone")

    engine.add_broadcast_callback(boom)
    engine.add_broadcast_callback(lambda s: seen.append("after"))
    engine._broadcast({})
    assert seen == ["after"]


def test_remove_callback_removes_only_that_callback():
    engine = NuclearAIChartEngine()
    seen: list[str] = []

    def keep(_state: dict) -> None:
        seen.append("keep")

    def drop(_state: dict) -> None:
        seen.append("drop")

    engine.add_broadcast_callback(keep)
    engine.add_broadcast_callback(drop)
    engine.remove_broadcast_callback(drop)
    engine._broadcast({})
    assert seen == ["keep"]


def test_remove_matches_by_identity_not_equality():
    engine = NuclearAIChartEngine()
    fn = lambda s: None  # noqa: E731
    engine.add_broadcast_callback(fn)
    engine.remove_broadcast_callback(lambda s: None)  # a different object
    assert len(engine._broadcast_callbacks) == 1


# ── News injection ───────────────────────────────────────────────────────────


def test_inject_without_a_scorer_reports_unavailable_not_a_score():
    engine = NuclearAIChartEngine()
    result = engine.inject_news_event("anything")
    assert result == {
        "severity": 0,
        "action": "normal",
        "explanation": "Scorer unavailable",
    }
    assert len(engine._nuclear_events) == 0


def test_inject_scores_the_event_and_records_it(monkeypatch):
    scorer = FakeScorer(severity=3, action="normal")
    monkeypatch.setattr(eng, "_get_wordmap_scorer", lambda: scorer)
    engine = NuclearAIChartEngine()

    result = engine.inject_news_event("rates held", volatility=1.5, sentiment=-0.2)

    assert scorer.calls == [("rates held", 1.5, -0.2)]
    assert isinstance(result, dict)
    assert engine._last_nuclear == result
    (event,) = engine._nuclear_events
    assert event["text"] == "rates held"
    assert event["severity"] == 3
    assert event["action"] == "normal"


def test_inject_truncates_the_recorded_text_to_200_characters(monkeypatch):
    monkeypatch.setattr(eng, "_get_wordmap_scorer", lambda: FakeScorer(severity=1))
    engine = NuclearAIChartEngine()
    engine.inject_news_event("x" * 500)
    assert len(engine._nuclear_events[-1]["text"]) == 200


def test_high_severity_event_is_broadcast_immediately(monkeypatch):
    monkeypatch.setattr(eng, "_get_wordmap_scorer", lambda: FakeScorer(severity=NUCLEAR_ALERT_SEVERITY))
    engine = NuclearAIChartEngine()
    pushed: list[dict] = []
    engine.add_broadcast_callback(pushed.append)
    engine.inject_news_event("nuclear test")
    assert len(pushed) == 1


def test_low_severity_event_is_not_broadcast(monkeypatch):
    monkeypatch.setattr(eng, "_get_wordmap_scorer", lambda: FakeScorer(severity=NUCLEAR_ALERT_SEVERITY - 1))
    engine = NuclearAIChartEngine()
    pushed: list[dict] = []
    engine.add_broadcast_callback(pushed.append)
    engine.inject_news_event("routine")
    assert pushed == []


# ── Equity curve ─────────────────────────────────────────────────────────────


def test_equity_point_drawdown_is_relative_to_balance():
    engine = NuclearAIChartEngine()
    engine.record_equity_point(equity=950.0, balance=1000.0, annotation="dip")
    point = engine._equity_curve[-1]
    assert point["equity"] == 950.0
    assert point["drawdown"] == -5.0
    assert point["annotation"] == "dip"


def test_equity_point_with_no_balance_has_zero_drawdown_not_a_division_error():
    engine = NuclearAIChartEngine()
    engine.record_equity_point(equity=100.0, balance=0.0)
    assert engine._equity_curve[-1]["drawdown"] == 0.0


def test_equity_curve_is_capped(monkeypatch):
    engine = NuclearAIChartEngine()
    for i in range(MAX_EQUITY_PTS + 25):
        engine.record_equity_point(equity=float(i), balance=1.0)
    assert len(engine._equity_curve) == MAX_EQUITY_PTS
    assert engine._equity_curve[-1]["equity"] == float(MAX_EQUITY_PTS + 24)


# ── Gauge ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("severity", "label", "flashing"),
    [
        (0, "NORMAL", False),
        (4, "NORMAL", False),
        (5, "ELEVATED", False),
        (7, "HIGH", True),
        (9, "CRITICAL", True),
        (10, "CRITICAL", True),
    ],
)
def test_gauge_label_follows_the_severity_thresholds(severity, label, flashing):
    gauge = NuclearAIChartEngine()._build_geopolitical_gauge({"severity": severity})
    assert gauge["label"] == label
    assert gauge["flashing"] is flashing
    assert gauge["severity"] == severity


def test_gauge_score_is_capped_at_100():
    gauge = NuclearAIChartEngine()._build_geopolitical_gauge({"severity": 99})
    assert gauge["score"] == 100


def test_gauge_with_no_severity_reads_as_normal_zero():
    gauge = NuclearAIChartEngine()._build_geopolitical_gauge({})
    assert gauge["score"] == 0
    assert gauge["label"] == "NORMAL"


# ── Lifecycle ────────────────────────────────────────────────────────────────


def test_start_then_stop_runs_the_tick_loop_and_stops_it(monkeypatch):
    monkeypatch.setattr(eng, "TICK_INTERVAL_S", 0.001)
    engine = NuclearAIChartEngine()
    engine._build_state = lambda: {"tick": True}  # keep the tick off the real components

    async def scenario() -> None:
        task = asyncio.create_task(engine.start())
        await asyncio.sleep(0.05)
        await engine.stop()
        await asyncio.wait_for(task, timeout=2.0)

    asyncio.run(scenario())
    assert engine._running is False
    assert engine._tick_count > 0


def test_a_tick_error_is_logged_and_the_loop_keeps_running(monkeypatch):
    monkeypatch.setattr(eng, "TICK_INTERVAL_S", 0.001)
    engine = NuclearAIChartEngine()
    calls = {"n": 0}

    def flaky() -> dict:
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("bad tick")
        return {"ok": True}

    engine._build_state = flaky

    async def scenario() -> None:
        task = asyncio.create_task(engine._tick_loop())
        await asyncio.sleep(0.05)
        engine._running = False
        await asyncio.wait_for(task, timeout=2.0)

    engine._running = True
    asyncio.run(scenario())
    assert calls["n"] >= 2
    assert engine._tick_count >= 1
