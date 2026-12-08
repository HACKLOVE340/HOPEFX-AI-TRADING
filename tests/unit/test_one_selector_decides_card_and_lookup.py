"""The card and the model's lookup protocol are chosen by ONE selector.

Measured 2026-12-08 over the 44 frozen cases (ai/evals/cases/chat_tool_selection_v1.json):
``ai.generative_ui.intent.select`` picked a lookup, and so put a card beside
the answer, for 7 questions that ``ai.assistant.latency.needs_lookup`` judged
unable to use one. On a local model those turns went out with no tool protocol,
so the model answered with no data beside a card that had data. Its text could
contradict the card: c16, c18 (wallet/cash), c19, c23 (platform up/degraded),
c24, c26 (outages). c30 (news) was also selected without the protocol, but research
is not prefetched, so it had no card; it is kept here because the selector picks a
lookup for it and the model should be able to run that lookup.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai.assistant import latency
from ai.generative_ui import intent

CASES = {
    c["id"]: c
    for c in json.loads(
        (Path(__file__).resolve().parents[2] / "ai/evals/cases/chat_tool_selection_v1.json").read_text()
    )["cases"]
}
CARD_WITHOUT_PROTOCOL = ["c16", "c18", "c19", "c23", "c24", "c26", "c30"]
HARMLESS_PROTOCOL_WITHOUT_CARD = ["c34", "c35", "c36", "c37", "c41"]


@pytest.mark.parametrize("case_id", CARD_WITHOUT_PROTOCOL)
def test_a_question_that_gets_a_card_also_gets_the_lookup_protocol(case_id):
    message = CASES[case_id]["message"]
    assert intent.select(message).tool is not None, "the case no longer selects a card"
    assert latency.needs_lookup(message), f"{case_id} {message!r}: card shown, model sent no lookup protocol"


def test_no_frozen_case_gets_a_card_without_the_protocol():
    missing = [
        cid for cid, c in CASES.items() if intent.select(c["message"]).tool and not latency.needs_lookup(c["message"])
    ]
    assert missing == []


@pytest.mark.parametrize("case_id", HARMLESS_PROTOCOL_WITHOUT_CARD)
def test_the_refusal_and_definition_cases_keep_the_protocol_and_get_no_card(case_id):
    message = CASES[case_id]["message"]
    assert intent.select(message).tool is None
    assert latency.needs_lookup(message)


def test_small_talk_still_gets_neither():
    for message in ("hi", "thanks", "How do I turn on two-factor authentication for my account?"):
        assert intent.select(message).tool is None
        assert not latency.needs_lookup(message)


# ── the note the model is given on a card turn ──────────────────────────────


@pytest.mark.parametrize("case_id", ["c01", "c16", "c19", "c24", "c26"])
def test_a_card_turn_tells_the_model_the_card_is_shown(case_id):
    from ai.generative_ui.chat_cards import NOTE_MAX_CHARS, card_note

    note = card_note(CASES[case_id]["message"])
    assert note, "no note on a card turn"
    assert "\n" not in note.strip(), "the note is one line"
    assert len(note) <= NOTE_MAX_CHARS
    assert latency.estimate_tokens(note) <= 60
    assert "contradict" in note and "again" in note
    assert any(ch.isdigit() for ch in note) is False, "the note carries no figures"


def test_the_note_is_given_only_when_a_card_is_actually_prefetched():
    """The note must never claim a card that is not shown. The prefetch runs only
    the offline lookups (``retrieval.lookup_selection``); research (c27, c29, c30)
    is selected but not prefetched, so it gets no card and no note."""
    from ai.assistant.retrieval import lookup_selection
    from ai.generative_ui.chat_cards import card_note

    wrong = [
        cid for cid, c in CASES.items() if bool(card_note(c["message"])) != (lookup_selection(c["message"]) is not None)
    ]
    assert wrong == []


@pytest.mark.parametrize(
    "message", ["hi", "Explain what a drawdown limit is in general terms", "Buy 1 lot of gold now"]
)
def test_no_card_no_note(message):
    from ai.generative_ui.chat_cards import card_note

    assert card_note(message) == ""
