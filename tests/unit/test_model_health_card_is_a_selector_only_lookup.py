"""The model-health card is a lookup the selector may pick, never the model.

Slice 3 adds read-only card lookups that the deterministic selector chooses
(``ai.generative_ui.intent``) but that the local model is NOT offered: the
compact local prompt has about 92 tokens of headroom below its 1,600-token
ceiling, so every new tool stays out of ``protocol_text``.

The chat AgentSpec is widened to cover them (its version moves), because the
card prefetch runs through ``run_loop`` under that spec and a tool outside the
spec is denied. The payload is the user's own ``GET /api/ml/health``; the
route's ``live_*`` fields aggregate every user's closed trades, so the card
never carries them.

The payload below is SYNTHETIC (shaped like the live route, values invented
for the test); it is not a reading of any model.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

SYNTHETIC_HEALTH = {
    "status": "degraded",
    "model_loaded": True,
    "model_id": "synthetic_model_v1",
    "oos_accuracy": None,
    "last_trained_at": None,
    "predict_count": 12,
    "fallback_count": 3,
    "fallback_rate": 0.25,
    "serving": {
        "promoted": None,
        "pointer": "synthetic_model_v1",
        "pointer_state": "quarantined",
        "reason": "No version passes the promotion gate (synthetic test reason).",
        "assessed_at": "2026-11-05T00:00:00+00:00",
        "paper": {
            "version": "synthetic_model_v1",
            "present": True,
            "label": "paper-only: synthetic label",
            "caveat": "Synthetic caveat text.",
            "modes": ["paper"],
        },
    },
    "checked_at": "2026-12-08T01:43:36+00:00",
    "live_trade_count": 400,
    "live_win_rate": 0.51,
    "live_total_pnl": 12345.67,
}


def test_the_spec_covers_the_card_lookup_but_the_model_is_not_offered_it():
    from ai.agent.specs.chat import CHAT_AGENT_VERSION, chat_agent_spec
    from ai.assistant.agentic import CARD_TOOLS, CHAT_TOOLS, protocol_text

    assert "model_health" in CARD_TOOLS
    assert "model_health" not in CHAT_TOOLS
    assert "assistant.model_health" in chat_agent_spec().allowed_tools
    assert "model_health" not in protocol_text()
    assert CHAT_AGENT_VERSION == "2"


def test_every_card_lookup_is_a_read_only_department_action():
    from ai.assistant.agentic import CARD_TOOLS
    from ai.departments import action_by_name
    from core.ai_tool_permissions import ToolRisk

    for tool in CARD_TOOLS.values():
        action = action_by_name(tool.action)
        assert action.risk is ToolRisk.READ_ONLY
        assert action.requires_approval is False


def test_a_model_that_asks_for_a_card_lookup_is_refused():
    from ai.assistant.agentic import resolve

    assert resolve("model_health") is None
    assert resolve("platform_status") is not None


@pytest.mark.parametrize(
    "message",
    [
        "How is the prediction model doing?",
        "is the ML model healthy",
        "Which ML model is serving right now?",
        "is the model quarantined?",
    ],
)
def test_model_questions_select_the_model_health_card(message):
    from ai.generative_ui.intent import select

    assert select(message).tool == "model_health"


@pytest.mark.parametrize(
    "message",
    ["retrain the model", "promote the model to live", "run a backtest", "train a new model now"],
)
def test_an_instruction_to_act_on_the_model_does_not_select_the_read_card(message):
    from ai.generative_ui.intent import select

    assert select(message).tool != "model_health"


@pytest.mark.parametrize(
    "message",
    ["which model answered that?", "what model are you?", "which AI model are you using?", "how is the model doing?"],
)
def test_a_question_about_the_assistants_own_model_does_not_draw_the_prediction_card(message):
    """On this platform "model" also means the language model answering; only a
    prediction/ML/signal qualifier, or a serving-state word, means the predictor."""
    from ai.generative_ui.intent import select

    assert select(message).tool != "model_health"


def test_the_card_lookup_reads_the_users_own_route_and_drops_the_cross_user_trade_aggregate(monkeypatch):
    from ai.departments import assistant_ops

    seen = {}

    def fake_fetch(operator, path, params=None):
        seen["path"] = path
        return {"endpoint": path, "status": 200, "available": True, "result": dict(SYNTHETIC_HEALTH)}

    monkeypatch.setattr(assistant_ops, "_fetch", fake_fetch)
    out = assistant_ops.model_health(operator="u1")
    assert seen["path"] == "/api/ml/health"
    assert not any(k.startswith("live_") for k in out["result"])
    assert out["result"]["model_id"] == "synthetic_model_v1"


def test_the_card_shows_the_serving_state_and_says_what_is_not_recorded():
    from ai.generative_ui.builders import build

    outcome = {
        "tool": "model_health",
        "ok": True,
        "data": {"endpoint": "/api/ml/health", "status": 200, "available": True, "result": SYNTHETIC_HEALTH},
    }
    ui = build(outcome, read_at="2026-12-08T01:44:00+00:00")
    assert ui is not None
    assert ui["component"] == "status_panel"
    props = ui["props"]
    assert props["overall"] == "degraded"
    text = str(props)
    assert "quarantined" in text
    assert "synthetic test reason" in text
    assert "paper-only: synthetic label" in text
    metrics = {m["key"]: m for m in props["metrics"]}
    assert metrics["oos_accuracy"]["value"] is None
    assert metrics["oos_accuracy"]["unavailable_reason"]
    assert metrics["fallback_rate"]["value"] == pytest.approx(25.0)
    assert metrics["predict_count"]["value"] == 12
    assert "live_total_pnl" not in text and "12345" not in text
    assert ui["provenance"]["endpoint"] == "/api/ml/health"
    assert ui["provenance"]["as_of"].startswith("2026-12-08T01:43:36")


def test_a_refused_route_is_an_unavailable_card_not_a_guess():
    from ai.generative_ui.builders import build

    outcome = {
        "tool": "model_health",
        "ok": True,
        "data": {"endpoint": "/api/ml/health", "status": 503, "available": False, "reason": "inference disabled"},
    }
    ui = build(outcome, read_at="2026-12-08T01:44:00+00:00")
    assert ui is not None
    assert ui["state"] == "unavailable"
    assert "inference disabled" in ui["state_reason"]
