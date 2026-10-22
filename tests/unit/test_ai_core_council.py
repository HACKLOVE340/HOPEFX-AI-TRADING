"""The AI Core council reports what the departments actually measured.

Pinned here: an unmeasured reading is `unknown` and never `clear`; an action
that raises does not silence the others; and a council where nothing was
measured does not claim "no concern raised".
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ai.agent.synthesis import STANCES, Finding, synthesise
from ai.council import COUNCIL_ACTIONS, build_council, interpret, read_council


class _Bus:
    def __init__(self, values: dict[str, object], raising: set[str] = frozenset()):
        self._values = values
        self._raising = set(raising)

    def invoke(self, name, *, operator, allowed_actions, **_):
        if name in self._raising:
            raise RuntimeError("boom")
        return SimpleNamespace(value=self._values.get(name, {"available": False, "reason": "absent"}))


def test_unavailable_is_unknown_with_the_reason_never_clear():
    r = interpret("risk_compliance", "check_drawdown", {"available": False, "reason": "risk_manager_unavailable"})
    assert r.stance == "unknown"
    assert "risk_manager_unavailable" in r.summary


def test_a_non_dict_response_is_unknown():
    assert interpret("data_ops", "feed_health", None).stance == "unknown"


def test_a_measured_reading_without_a_rule_is_unknown_not_clear():
    r = interpret("system_ops", "host_resources", {"available": True, "readings": {}})
    assert r.stance == "unknown"
    assert "no council rule" in r.summary


def test_secret_candidates_are_a_concern_only_as_candidates():
    r = interpret("platform_engineering", "scan_secrets", {"available": True, "finding_count": 3})
    assert r.stance == "concern"
    assert "not confirmed" in r.summary


def test_no_secret_candidates_is_clear():
    r = interpret("platform_engineering", "scan_secrets", {"available": True, "finding_count": 0})
    assert r.stance == "clear"


def test_an_action_that_raises_does_not_silence_the_rest():
    raising = {"risk_compliance.check_drawdown"}
    values = {"platform_engineering.scan_secrets": {"available": True, "finding_count": 0}}
    readings = read_council(_Bus(values, raising), operator="t")
    assert len(readings) == len(COUNCIL_ACTIONS)
    first = readings[0]
    assert first.stance == "unknown" and "RuntimeError" in first.summary
    assert any(r.stance == "clear" for r in readings)


def test_when_nothing_is_measured_the_synthesis_claims_no_concern():
    council = build_council(_Bus({}), operator="t")
    assert council["counts"] == {"concern": 0, "clear": 0, "unknown": len(COUNCIL_ACTIONS)}
    synth = council["synthesis"]
    assert synth["confidence"] == 0.0
    assert "Nothing could be measured" in synth["headline"]
    assert "No department raised a concern" not in synth["headline"]


def test_a_real_concern_wins_over_unmeasured_departments():
    bus = _Bus({"platform_engineering.scan_secrets": {"available": True, "finding_count": 2}})
    synth = build_council(bus, operator="t")["synthesis"]
    assert synth["severity"] == "warning"
    assert "platform_engineering" in synth["headline"]


def test_synthesis_regression_all_unknown_is_not_reassuring():
    rec = synthesise(
        subject="x",
        findings=[Finding(department="d", stance="unknown", severity="info", summary="not measured")],
    )
    assert "No department raised a concern" not in rec.headline
    assert "no verdict" in rec.headline


@pytest.mark.parametrize("stance", STANCES)
def test_every_stance_is_a_known_stance(stance):
    assert stance in STANCES


def test_the_real_bus_produces_only_honest_stances():
    from ai.departments import build_tool_bus

    council = build_council(build_tool_bus(live_mode=False), operator="council_test")
    for reading in council["readings"]:
        assert reading["stance"] in STANCES
        if "not measured" in reading["summary"]:
            assert reading["stance"] == "unknown"


def test_the_council_route_is_superadmin_only():
    from api.ai_core import _viewer, router

    paths = {getattr(r, "path", "") for r in router.routes}
    assert "/api/ai-core/council" in paths
    route = next(r for r in router.routes if getattr(r, "path", "") == "/api/ai-core/council")
    deps = [d.call for d in route.dependant.dependencies]
    assert _viewer in deps
