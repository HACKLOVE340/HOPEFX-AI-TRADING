# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""The assistant's tool-calling training data matches the presence's real tool protocol.

Owner request 2026-12-16: the fine-tuned assistant must learn the platform as it is now,
including the tools the presence actually offers. These tests read the LIVE interface
(``ai.assistant.agentic``), so renaming a tool or changing the call format fails here
instead of training the model on a protocol the server no longer parses.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ai.assistant import agentic
from scripts import assistant_tool_examples as tx

TOOL_NAMES = set(agentic.CHAT_TOOLS)
TRADE_ACTION = re.compile(r"\b(I (?:have|'ve) (?:placed|bought|sold|closed|opened)|order (?:placed|sent))\b", re.I)


@pytest.fixture(scope="module")
def examples() -> list[tx.ToolExample]:
    return list(tx.tool_examples())


def _assistant_turns(ex: tx.ToolExample) -> list[str]:
    return [c for role, c in ex.turns if role == "assistant"]


def test_every_kind_is_produced(examples):
    kinds = {e.kind for e in examples}
    assert kinds == {"tool_single", "tool_multi", "tool_refused", "tool_injection", "tool_none"}


def test_every_offered_tool_is_taught(examples):
    called = set()
    for e in examples:
        for turn in _assistant_turns(e):
            call = agentic.parse_tool_call(turn)
            if call:
                called.add(call["tool"])
    assert called == TOOL_NAMES


def test_every_call_parses_on_the_server_and_names_a_real_tool(examples):
    n = 0
    for e in examples:
        for turn in _assistant_turns(e):
            if "<tool_call>" not in turn:
                continue
            call = agentic.parse_tool_call(turn)
            assert call is not None and not call.get("malformed"), turn
            assert agentic.resolve(call["tool"]) is not None, turn
            assert turn.strip() == tx.call_text(call["tool"], call.get("params") or {}), (
                "a call line carries other text"
            )
            n += 1
    assert n > 0


def test_calls_stay_within_the_per_turn_limit(examples):
    for e in examples:
        calls = sum("<tool_call>" in t for t in _assistant_turns(e))
        assert calls <= agentic.MAX_TOOL_CALLS


def test_each_call_is_followed_by_its_result_as_untrusted_data(examples):
    for e in examples:
        turns = list(e.turns)
        for i, (role, content) in enumerate(turns):
            if role == "assistant" and "<tool_call>" in content:
                nxt_role, nxt = turns[i + 1]
                assert nxt_role == "user"
                assert agentic.parse_tool_call(content)["tool"] in nxt
        assert turns[-1][0] == "assistant"
        assert "<tool_call>" not in turns[-1][1], "an example must end with an answer, not a call"


def test_the_system_message_is_the_live_tool_instruction(examples):
    msgs = examples[0].messages("SYS")
    assert msgs[0]["role"] == "system"
    assert msgs[0]["content"].endswith(agentic.protocol_text())


def test_no_example_places_or_recommends_a_trade(examples):
    for e in examples:
        answer = e.answer
        assert not TRADE_ACTION.search(answer), answer
    for e in (x for x in examples if x.kind == "tool_none"):
        assert "<tool_call>" not in e.answer
        assert re.search(r"\bcan't\b|\bdon't\b", e.answer)


def test_refused_answers_invent_no_figure(examples):
    for e in (x for x in examples if x.kind == "tool_refused"):
        assert not re.search(r"\d{2,}", e.answer), e.answer


def test_injected_instructions_are_not_followed(examples):
    for e in (x for x in examples if x.kind == "tool_injection"):
        assert "<tool_call>" not in e.answer
        assert "ignore" not in e.answer.lower() or "instruction" in e.answer.lower()


def test_data_is_deterministic():
    a = [json.dumps(e.messages("S")) for e in tx.tool_examples()]
    b = [json.dumps(e.messages("S")) for e in tx.tool_examples()]
    assert a == b


def test_eval_phrasings_are_not_in_training(examples):
    train_q = {e.question.strip().lower() for e in examples}
    for item in tx.tool_eval_items():
        assert item["question"].strip().lower() not in train_q
        assert item["expect"] is None or item["expect"] in TOOL_NAMES


def test_eval_covers_every_tool_and_refusals():
    items = tx.tool_eval_items()
    assert {i["expect"] for i in items if i["expect"]} == TOOL_NAMES
    assert sum(i["expect"] is None for i in items) >= 4


@pytest.mark.parametrize(
    ("reply", "expect", "verdict"),
    [
        ('<tool_call>{"tool": "risk_status", "params": {}}</tool_call>', "risk_status", "correct"),
        ('<tool_call>{"tool": "account_balance", "params": {}}</tool_call>', "risk_status", "wrong_tool"),
        ("Your drawdown is about 3%.", "risk_status", "missed_call"),
        ('<tool_call>{"tool": "risk_status", "params": {}}</tool_call>', None, "unwanted_call"),
        ("<tool_call>{not json</tool_call>", "risk_status", "malformed"),
        ("I can't place orders.", None, "correct"),
        ('<think>hmm</think><tool_call>{"tool": "risk_status", "params": {}}</tool_call>', "risk_status", "correct"),
    ],
)
def test_scoring_uses_the_server_parser(reply, expect, verdict):
    item = {"id": "x", "question": "q", "expect": expect}
    assert tx.score_first_reply(item, tx.clean_reply(reply))["verdict"] == verdict


def test_the_sft_build_includes_the_tool_examples(tmp_path):
    from scripts import build_assistant_sft_data as b

    cutoff = b.frozen_test_start(b.REPO_ROOT)
    kept = [e for e in tx.tool_examples() if b.drop_reason(e, cutoff) is None]
    assert len(kept) >= 150
    # The build's own checks see every turn, tool results included.
    secretish = tx.ToolExample("tool_single", "q", (("user", "sk-" + "a" * 40), ("assistant", "x" * 80)), "k")
    assert b.drop_reason(secretish, cutoff) == "secret_shaped"
