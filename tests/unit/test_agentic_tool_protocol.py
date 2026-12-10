"""Tool-call protocol helpers in ai/assistant/agentic.py.

These decide what the model is allowed to ask for and what it is shown back.
Pinned behaviour:

* only the declared tools resolve, by short or `assistant.` name;
* only declared parameters survive, cast to their type; bad values are dropped,
  never passed through;
* bulk series (`bars`) are not put in front of the model;
* a refused or unavailable lookup is recorded as a failed outcome, with its
  reason, so the answer can say so rather than invent the figure.
"""

from __future__ import annotations

from ai.assistant import agentic


def test_protocol_text_offers_every_tool_and_forbids_order_placement():
    text = agentic.protocol_text()
    for name in agentic.CHAT_TOOLS:
        assert f"- {name}:" in text
    assert "cannot place, change or cancel orders" in text
    assert "<tool_call>" in text


def test_parse_tool_call_reads_a_well_formed_call():
    call = agentic.parse_tool_call('<tool_call>{"tool": "risk_status", "params": {}}</tool_call>')
    assert call == {"tool": "risk_status", "params": {}}


def test_parse_tool_call_accepts_name_as_an_alias_and_ignores_non_dict_params():
    call = agentic.parse_tool_call('<tool_call>{"name": "risk_status", "params": "oops"}</tool_call>')
    assert call == {"tool": "risk_status", "params": {}}


def test_parse_tool_call_returns_none_when_the_model_simply_answered():
    assert agentic.parse_tool_call("Your drawdown is 2%.") is None
    assert agentic.parse_tool_call("") is None
    assert agentic.parse_tool_call(None) is None


def test_parse_tool_call_flags_invalid_json_as_malformed():
    assert agentic.parse_tool_call("<tool_call>{not json}</tool_call>")["malformed"] is True


def test_parse_tool_call_does_not_treat_a_json_array_as_a_call():
    # Only a `{...}` object is a tool call. A tag around anything else used to
    # count as ordinary model text and was shown and saved verbatim (Generative
    # UI audit §4); it is now malformed: refused, never shown, never run.
    call = agentic.parse_tool_call("<tool_call>[1, 2]</tool_call>")
    assert call is not None and call.get("malformed") is True and call["tool"] == ""


def test_resolve_accepts_short_and_full_names_and_rejects_unknown():
    assert agentic.resolve("risk_status") is agentic.CHAT_TOOLS["risk_status"]
    assert agentic.resolve("assistant.risk_status") is agentic.CHAT_TOOLS["risk_status"]
    assert agentic.resolve("  market_chart ") is agentic.CHAT_TOOLS["market_chart"]
    assert agentic.resolve("place_order") is None
    assert agentic.resolve("") is None
    assert agentic.resolve(None) is None


def test_clean_params_keeps_only_declared_parameters_and_casts_them():
    tool = agentic.CHAT_TOOLS["market_chart"]
    cleaned = agentic.clean_params(tool, {"symbol": "XAUUSD", "limit": "50", "exec": "rm -rf", "timeframe": None})
    assert cleaned == {"symbol": "XAUUSD", "limit": 50, "timeframe": "None"}
    assert "exec" not in cleaned


def test_clean_params_drops_a_value_that_cannot_be_cast():
    tool = agentic.CHAT_TOOLS["recent_incidents"]
    assert agentic.clean_params(tool, {"limit": "many"}) == {}


def test_model_view_hides_bulk_series_but_keeps_the_rest():
    value = {"symbol": "XAUUSD", "bars": [1, 2, 3], "stale": False}
    assert agentic._model_view(value) == {"symbol": "XAUUSD", "stale": False}
    assert agentic._model_view("plain") == "plain"


def test_absorb_records_available_and_unavailable_outcomes_and_fences_each_once():
    turn = agentic._Turn()
    observations = [
        {"tool": "assistant.risk_status", "value": {"available": True, "equity": 100.0, "bars": [1]}},
        {"tool": "assistant.account_balance", "value": {"available": False, "reason": "no broker"}},
    ]
    agentic._absorb(turn, observations)
    assert [o.ok for o in turn.outcomes] == [True, False]
    assert turn.outcomes[1].error == "no broker"
    assert len(turn.scratch) == 2
    assert "bars" not in turn.scratch[0]["content"]
    assert turn.scratch[0]["role"] == "user"

    # Calling again with the same list must not fence the same observations twice.
    agentic._absorb(turn, observations)
    assert len(turn.outcomes) == 2


def test_absorb_handles_a_non_dict_value_as_no_result():
    turn = agentic._Turn()
    agentic._absorb(turn, [{"tool": "assistant.platform_status", "value": None}])
    assert turn.outcomes[0].ok is False
    assert turn.outcomes[0].error == "no result"


def test_refuse_records_a_failed_outcome_for_an_unnamed_tool():
    turn = agentic._Turn()
    agentic._refuse(turn, "", "tool not allowed")
    assert turn.outcomes[0].tool == "(unnamed)"
    assert turn.outcomes[0].ok is False
    assert turn.outcomes[0].error == "tool not allowed"
    assert turn.scratch[0]["role"] == "user"


def test_tool_outcome_as_dict_is_stable():
    outcome = agentic.ToolOutcome("assistant.risk_status", True, {"equity": 1.0})
    assert outcome.as_dict() == {
        "tool": "assistant.risk_status",
        "ok": True,
        "data": {"equity": 1.0},
        "error": None,
    }
