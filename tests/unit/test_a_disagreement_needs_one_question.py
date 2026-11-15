"""A disagreement is only a disagreement about the same question.

The council panel was showing eighteen disagreement lines for three concerns and
six clears. Every line paired a concern with every clear, so the same two facts
("the model layer is offline", "the drawdown is inside its limit") appeared
eleven times in different combinations, each time implying that two departments
had looked at one thing and reached opposite conclusions. They had not: they had
answered different questions.

That is worse than noise. A panel whose disagreement section is always full is a
panel whose disagreement section is never read, and the one real contradiction —
two readings of the same quantity that disagree — would arrive in the same wall
of text. So a finding now names the question it answers, and pairing happens
inside a question.

The older contract is kept: a caller that names no topics has asserted one
subject for the whole call, and its findings are still paired against each other.
"""

from __future__ import annotations

import pytest

from ai.agent.synthesis import Finding, synthesise


def _finding(department: str = "risk_compliance", stance: str = "concern", severity: str = "warning", **kw):
    return Finding(
        department=department,
        stance=stance,
        severity=severity,
        summary=kw.pop("summary", f"{department} says {stance}"),
        **kw,
    )


# ── pairing ───────────────────────────────────────────────────────────────────


def test_two_readings_about_different_questions_are_not_a_disagreement():
    rec = synthesise(
        subject="the platform's current state",
        findings=[
            _finding("system_ops", "concern", "critical", summary="the model layer is offline", topic="model_layer"),
            _finding(
                "risk_compliance", "clear", "info", summary="drawdown is inside the limit", topic="portfolio_risk"
            ),
        ],
    )
    assert rec.severity == "critical", "the concern was dropped because nobody contradicted it"
    assert rec.disagreements == [], "two different questions were reported as a contradiction"


def test_two_readings_about_one_question_are_a_disagreement():
    """The case the section exists for, and it still fires."""
    rec = synthesise(
        subject="portfolio risk",
        findings=[
            _finding("risk_compliance", "concern", "critical", summary="drawdown breached", topic="portfolio_risk"),
            _finding(
                "markets_execution", "clear", "info", summary="drawdown is inside the limit", topic="portfolio_risk"
            ),
        ],
    )
    assert len(rec.disagreements) == 1
    text = rec.disagreements[0]
    assert "risk_compliance" in text and "markets_execution" in text
    assert "drawdown breached" in text and "drawdown is inside the limit" in text


def test_the_older_contract_still_pairs_findings_that_name_no_question():
    rec = synthesise(
        subject="XAUUSD exposure",
        findings=[
            _finding("risk_compliance", "concern", "critical"),
            _finding("research_intelligence", "clear", "info", summary="Regime is calm."),
        ],
    )
    assert rec.disagreements, "a caller that named one subject lost its disagreement"


def test_one_named_and_one_unnamed_question_are_not_paired():
    """Mixed input cannot show the two are about one thing, so it does not claim they are."""
    rec = synthesise(
        subject="s",
        findings=[
            _finding("risk_compliance", "concern", "warning", topic="portfolio_risk"),
            _finding("research_intelligence", "clear", "info", summary="Regime is calm."),
        ],
    )
    assert rec.disagreements == []


def test_the_printed_list_is_capped_and_counts_what_it_left_out():
    """Nine contradictory pairs is a wall of text saying one thing; the cap is stated, not silent."""
    findings = [
        _finding(f"dept_c{i}", "concern", "warning", summary=f"concern {i}", topic="one_question") for i in range(3)
    ] + [_finding(f"dept_k{i}", "clear", "info", summary=f"clear {i}", topic="one_question") for i in range(3)]
    rec = synthesise(subject="s", findings=findings)
    assert len(rec.disagreements) == 7, rec.disagreements
    assert "and 3 further contradictory pair(s)" in rec.disagreements[-1]


# ── the council's own readings ────────────────────────────────────────────────


def test_every_council_reading_names_a_question():
    """A reading with no topic would be paired against everything — the bug again."""
    from ai.council.session import COUNCIL_ACTIONS, TOPIC_BY_ACTION, Reading

    missing = [action for _, action in COUNCIL_ACTIONS if not TOPIC_BY_ACTION.get(action)]
    assert missing == [], f"council actions with no question named: {missing}"

    reading = Reading("system_ops", "host_resources", "clear", "info", "within ceiling")
    assert reading.topic == "host_capacity"
    assert reading.as_finding().topic == "host_capacity"


def test_an_explicit_topic_on_a_reading_is_not_overwritten():
    from ai.council.session import Reading

    reading = Reading("system_ops", "host_resources", "clear", "info", "x", topic="explicit")
    assert reading.topic == "explicit"


def test_the_council_panel_reports_no_contradictions_because_there_are_none():
    """The live panel's three concerns answer three different questions."""
    from ai.council.session import build_council

    class _Bus:
        """One reading per action, with the stances the live panel was showing."""

        def __init__(self, values):
            self.values = values

        def invoke(self, name, **_):
            class _Result:
                value = None

            result = _Result()
            result.value = self.values[name]
            return result

    values = {
        "risk_compliance.check_drawdown": {"available": True, "drawdown_pct": 1.0, "limit_pct": 20.0},
        "research_intelligence.score_regime": {
            "available": True,
            "regimes": [{"regime": "range_bound"}] * 7,
            "unmeasured": {},
            "unclassified": {"EURUSD": "200 bars read, detector returned UNKNOWN (confidence 0.30)"},
        },
        "system_ops.host_resources": {
            "available": True,
            "readings": {
                "cpu": {"measured": True, "value": 4.0, "context": {"samples": 3, "window_s": 0.2, "peak": 9.0}}
            },
            "unmeasured": {},
        },
    }

    # Every other action raises, which the council already turns into an unknown
    # reading — so the panel is a mix of concerns, clears and gaps.
    class _Partial(_Bus):
        def invoke(self, name, **_):
            if name not in self.values:
                raise KeyError(name)
            return super().invoke(name, **_)

    body = build_council(_Partial(values))
    synth = body["synthesis"]
    assert body["counts"]["concern"] >= 1, body["counts"]
    assert synth["disagreements"] == [], synth["disagreements"]
    assert synth["severity"] == "warning" or synth["severity"] == "critical"


@pytest.mark.parametrize(
    "left,right",
    [("concern", "clear"), ("clear", "concern")],
)
def test_stance_order_does_not_change_the_pairing(left, right):
    rec = synthesise(
        subject="s",
        findings=[
            _finding("a", left, "warning", summary="a says", topic="t"),
            _finding("b", right, "info", summary="b says", topic="t"),
        ],
    )
    assert len(rec.disagreements) == 1
