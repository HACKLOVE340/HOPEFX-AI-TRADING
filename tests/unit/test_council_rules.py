"""The council turns a reading into a stance.

Every department on the council reads real state through a tool-bus action. Until
this pass only one of the nine had a rule, so the other six that measured were
reported as `measured, no council rule yet` — counted, printed, and not voted
on. The synthesis was therefore computed over three readings out of nine and the
panel said "11% agreement" about a council that had mostly not spoken.

These tests pin the rules that replace that. Two things matter more than the
individual thresholds:

* **an unmeasured reading stays unknown.** A rule that reads a missing key and
  compares `None` to a ceiling produces "clear" from no measurement at all.
* **every summary states the ceiling it used.** A threshold an operator cannot
  see is a threshold they cannot argue with.
"""

from __future__ import annotations

import pytest

from ai.agent.synthesis import NO_RULE
from ai.council import session


ALL_ACTIONS = [action for _, action in session.COUNCIL_ACTIONS]


def _interp(action: str, value, department: str = "system_ops"):
    return session.interpret(department, action, value)


def test_every_council_action_can_produce_a_stance():
    """A measured reading with no rule is a vote nobody counted."""
    without = [a for a in ALL_ACTIONS if a not in session._RULES and a != "scan_secrets"]
    assert without == [], f"council actions with no rule: {without}"


@pytest.mark.parametrize("action", ALL_ACTIONS)
def test_an_unavailable_reading_is_unknown_and_keeps_the_reason(action):
    reading = _interp(action, {"available": False, "reason": "vendor_unavailable"})
    assert reading.stance == "unknown"
    assert "vendor_unavailable" in reading.summary


@pytest.mark.parametrize("action", ALL_ACTIONS)
def test_a_reading_without_a_rule_is_still_namespaced(action):
    """`no_rule` must never be reachable through the unavailable path."""
    reading = _interp(action, {"available": False})
    assert reading.stance != NO_RULE


# ── drawdown ─────────────────────────────────────────────────────────────────


def test_drawdown_passing_is_clear_and_failing_is_a_concern():
    assert _interp("check_drawdown", {"available": True, "passed": True}).stance == "clear"
    failed = _interp("check_drawdown", {"available": True, "passed": False, "reason": "12% > 10%"})
    assert failed.stance == "concern"
    assert "12% > 10%" in failed.summary


def test_drawdown_without_a_verdict_is_unknown_not_clear():
    reading = _interp("check_drawdown", {"available": True})
    assert reading.stance == "unknown"


# ── broker ───────────────────────────────────────────────────────────────────


def test_broker_state_is_reported_with_its_mode():
    clear = _interp("query_broker_status", {"available": True, "connected": True, "broker": "Paper", "mode": "paper"})
    assert clear.stance == "clear"
    assert "paper" in clear.summary

    dropped = _interp("query_broker_status", {"available": True, "connected": False, "broker": "Paper"})
    assert dropped.stance == "concern"
    assert "no order can reach a venue" in dropped.summary


def test_broker_without_a_connection_state_is_unknown():
    assert _interp("query_broker_status", {"available": True, "broker": "Paper"}).stance == "unknown"


# ── regime ───────────────────────────────────────────────────────────────────


def test_a_named_regime_is_reported_with_its_confidence():
    reading = _interp(
        "score_regime",
        {"available": True, "symbol": "XAUUSD", "regime": {"regime": "TRENDING_UP", "confidence": 0.72}},
    )
    assert reading.stance == "clear"
    assert "TRENDING_UP" in reading.summary
    assert "72%" in reading.summary


def test_unknown_regime_is_a_concern_because_it_scales_every_position():
    reading = _interp("score_regime", {"available": True, "regime": {"regime": "UNKNOWN"}})
    assert reading.stance == "concern"
    assert "fallback scale" in reading.summary


def test_a_regime_object_without_a_name_is_not_a_measurement():
    assert _interp("score_regime", {"available": True, "regime": {}}).stance == "unknown"
    assert _interp("score_regime", {"available": True, "regime": "TRENDING_UP"}).stance == "unknown"


# ── feeds ────────────────────────────────────────────────────────────────────


def test_an_empty_feed_map_is_not_a_healthy_feed():
    reading = _interp("feed_health", {"available": True, "sources": {}})
    assert reading.stance == "unknown"
    assert "validated no ticks" in reading.summary


def test_a_dead_source_is_a_concern_and_is_named():
    reading = _interp(
        "feed_health",
        {"available": True, "sources": {"yfinance": {"is_alive": True}, "twelvedata": {"is_alive": False}}},
    )
    assert reading.stance == "concern"
    assert "twelvedata" in reading.summary


def test_live_sources_are_clear():
    reading = _interp("feed_health", {"available": True, "sources": {"yfinance": {"is_alive": True}}})
    assert reading.stance == "clear"


# ── model layer ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("status", "stance"),
    [("ready", "clear"), ("degraded", "concern"), ("offline", "concern")],
)
def test_model_layer_status_maps_to_a_stance(status, stance):
    reading = _interp("service_health", {"available": True, "neural_engine": {"status": status, "reasons": []}})
    assert reading.stance == stance


def test_model_layer_without_a_status_is_unknown():
    assert _interp("service_health", {"available": True, "neural_engine": {}}).stance == "unknown"


# ── host ─────────────────────────────────────────────────────────────────────


def test_host_readings_state_the_ceiling_they_were_compared_with():
    reading = _interp(
        "host_resources",
        {"available": True, "readings": {"cpu": {"measured": True, "value": 12.5}}, "unmeasured": {}},
    )
    assert reading.stance == "clear"
    assert "90% ceiling" in reading.summary


def test_a_host_metric_at_its_ceiling_is_over_not_under():
    reading = _interp(
        "host_resources",
        {"available": True, "readings": {"memory": {"measured": True, "value": 90.0}}, "unmeasured": {}},
    )
    assert reading.stance == "concern"
    assert "memory 90.0%" in reading.summary


def test_an_unmeasured_host_metric_is_not_an_idle_machine():
    reading = _interp(
        "host_resources",
        {
            "available": True,
            "readings": {"cpu": {"measured": False, "value": 0.0}},
            "unmeasured": {"cpu": "psutil is not installed"},
        },
    )
    assert reading.stance == "unknown"
    assert "psutil is not installed" in reading.summary


def test_the_ceiling_is_configurable_and_a_bad_value_falls_back(monkeypatch):
    monkeypatch.setenv("COUNCIL_CPU_CEILING_PCT", "50")
    reading = _interp(
        "host_resources",
        {"available": True, "readings": {"cpu": {"measured": True, "value": 60}}, "unmeasured": {}},
    )
    assert reading.stance == "concern"
    assert "50% ceiling" in reading.summary

    monkeypatch.setenv("COUNCIL_CPU_CEILING_PCT", "not a number")
    assert session.ceilings().cpu_pct == 90.0
    monkeypatch.setenv("COUNCIL_CPU_CEILING_PCT", "250")
    assert session.ceilings().cpu_pct == 90.0


# ── failures ─────────────────────────────────────────────────────────────────


def test_refused_tool_calls_are_a_concern():
    reading = _interp(
        "recent_failures",
        {
            "available": True,
            "measured": {"security": {"tool_denials": {"measured": True, "value": 3.0}}},
            "unmeasured": {},
        },
    )
    assert reading.stance == "concern"
    assert "3 tool call(s)" in reading.summary


def test_unmeasured_failure_counters_are_named_not_zeroed():
    reading = _interp(
        "recent_failures",
        {"available": True, "measured": {}, "unmeasured": {"security": "no tool bus was provided"}},
    )
    assert reading.stance == "unknown"
    assert "no tool bus was provided" in reading.summary


def test_a_measured_zero_denial_is_clear():
    reading = _interp(
        "recent_failures",
        {
            "available": True,
            "measured": {"security": {"tool_denials": {"measured": True, "value": 0.0}}},
            "unmeasured": {},
        },
    )
    assert reading.stance == "clear"


# ── memory ───────────────────────────────────────────────────────────────────


def test_memory_durability_is_reported_rather_than_assumed():
    assert _interp("memory_health", {"available": True, "durable": True}).stance == "clear"
    volatile = _interp("memory_health", {"available": True, "durable": False})
    assert volatile.stance == "concern"
    assert "will not survive a restart" in volatile.summary
    unknown = _interp("memory_health", {"available": True, "durable": None, "durable_reason": "redis unreachable"})
    assert unknown.stance == "unknown"
    assert "redis unreachable" in unknown.summary


# ── secrets, unchanged but pinned ────────────────────────────────────────────


def test_secret_candidates_are_reported_as_candidates():
    reading = _interp("scan_secrets", {"available": True, "finding_count": 12})
    assert reading.stance == "concern"
    assert "not confirmed" in reading.summary


def test_no_secret_matches_is_clear():
    assert _interp("scan_secrets", {"available": True, "finding_count": 0}).stance == "clear"


# ── the whole council ────────────────────────────────────────────────────────


class _Bus:
    """A bus that answers every action with a plausible, complete reading."""

    VALUES = {
        "risk_compliance.check_drawdown": {"available": True, "passed": True},
        "markets_execution.query_broker_status": {
            "available": True,
            "connected": True,
            "broker": "PaperTradingBroker",
            "mode": "paper",
        },
        "research_intelligence.score_regime": {
            "available": True,
            "symbol": "XAUUSD",
            "regime": {"regime": "RANGING", "confidence": 0.61, "duration": 40},
        },
        "data_ops.feed_health": {"available": True, "sources": {"yfinance": {"is_alive": True}}},
        "system_ops.service_health": {"available": True, "neural_engine": {"status": "ready", "reasons": []}},
        "system_ops.host_resources": {
            "available": True,
            "readings": {"cpu": {"measured": True, "value": 20.0}, "memory": {"measured": True, "value": 40.0}},
            "unmeasured": {},
        },
        "system_ops.recent_failures": {
            "available": True,
            "measured": {"security": {"tool_denials": {"measured": True, "value": 0.0}}},
            "unmeasured": {},
        },
        "system_ops.model_serving": {
            "available": True,
            "promoted": "xgb_horizon5_v3",
            "pointer": "xgb_horizon5_v3",
            "pointer_state": "active",
            "reason": "xgb_horizon5_v3 is active and serving.",
            "paper": None,
        },
        "memory_ops.memory_health": {"available": True, "durable": True},
        "platform_engineering.scan_secrets": {"available": True, "finding_count": 0},
    }

    def invoke(self, name, **_):
        class _Result:
            value = _Bus.VALUES[name]

        return _Result()


def test_a_working_platform_produces_no_unanswered_council_lines():
    """The panel's "Measured, no council rule yet" line must be empty here."""
    council = session.build_council(_Bus())
    stances = [r["stance"] for r in council["readings"]]
    assert stances.count(NO_RULE) == 0
    assert council["counts"]["unknown"] == 0
    assert council["synthesis"]["confidence"] == 1.0
    assert council["synthesis"]["unmapped"] == []


def test_secret_candidates_confined_to_fixtures_are_not_a_standing_warning():
    reading = _interp("scan_secrets", {"available": True, "finding_count": 1451, "outside_fixtures": 0})
    assert reading.stance == "clear"
    assert "1451" in reading.summary and "test fixtures" in reading.summary


def test_secret_candidates_outside_fixtures_are_a_concern():
    reading = _interp(
        "scan_secrets",
        {"available": True, "finding_count": 20, "outside_fixtures": 3, "top_files": [{"file": "a.py", "count": 5}]},
    )
    assert reading.stance == "concern"
    assert "3 are outside test fixtures" in reading.summary
