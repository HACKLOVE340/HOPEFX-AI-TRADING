# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""WP-7: with no model, the assistant answers by cited local retrieval or abstains."""

from __future__ import annotations

import re

import pytest

from ai.assistant import retrieval
from ai.evals.memory_eval import Probe, evaluate_memory

# Questions a user asks, and the source that answers each — curated facts,
# pages, guides. Measured below with recall@k / MRR.
PROBES = [
    ("How does the kill switch work?", "kill switch"),
    ("What is prop-firm mode?", "Prop-firm mode"),
    ("How do I run a local model with Ollama?", "Running a local model with Ollama"),
    ("How are AI answers routed to a model?", "How AI answers are routed"),
    ("Can the assistant read images?", "The AI Assistant and images"),
    ("Which plan do I need for the strategy generator?", "AI Strategy Generator"),
    ("Where do I run a backtest?", "Backtest"),
    ("How do deposits reach my wallet?", "Wallet and payments"),
    ("What is the difference between paper trading and live trading?", "Paper trading and live trading"),
    ("How does chart pattern detection work?", "Chart AI and pattern detection"),
]
OFF_TOPIC = ["What is the capital of France?", "hello", "recipe for banana bread", "who won the 1998 world cup"]


def _search(question: str, k: int) -> list[str]:
    return [c.section.heading for c in retrieval.retrieve(question, limit=k)]


def measured_quality(k: int = 3):
    probes = []
    for q, expected in PROBES:
        got = _search(q, k)
        key = next((h for h in got if expected.lower() in h.lower()), f"missing:{expected}")
        probes.append(Probe(query=q, expected_key=key))
    return evaluate_memory(lambda *_: None, _search, {}, probes, k=k)


def test_retrieval_quality_is_measured_and_above_floor():
    result = measured_quality(k=3)
    print(f"retrieval recall@3={result.recall_at_k:.2f} MRR={result.mrr:.2f} misses={result.misses}")
    assert result.recall_at_k >= 0.8
    assert result.mrr >= 0.6


@pytest.mark.parametrize("question", [q for q, _ in PROBES[:4]])
def test_answers_cite_their_sources_and_say_they_are_not_a_model(question):
    ans = retrieval.answer(question, reranker=None)
    assert ans.answered, ans.text
    assert re.search(r"\[1\]", ans.text) and "Sources:" in ans.text
    assert retrieval.LABEL in ans.text
    # Every cited sentence is verbatim text from a retrieved section.
    bodies = " ".join(c.section.body for c in ans.candidates)
    for line in ans.text.split("\n\nSources:")[0].splitlines():
        sentence = re.sub(r" \[\d\]$", "", line).strip()
        assert sentence[:40] in re.sub(r"\s+", " ", bodies.replace("`", "`")) or sentence[:40] in bodies


@pytest.mark.parametrize("question", OFF_TOPIC)
def test_unknown_questions_abstain(question):
    ans = retrieval.answer(question)
    assert not ans.answered
    assert "will not guess" in ans.text and retrieval.LABEL in ans.text


def test_offline_text_uses_retrieval():
    """Fails if the WP-7 branch is removed from service.offline_text."""
    from ai.assistant.service import offline_text

    text = offline_text("How do I run a local model with Ollama?")
    assert retrieval.LABEL in text and "Sources:" in text


def test_status_reports_retrieval_is_not_a_language_model():
    from api.chat import _fallback_status

    status = _fallback_status()
    assert status["mode"] == "retrieval" and status["is_language_model"] is False
    assert status["label"] == retrieval.LABEL
    assert "usable" in status["reranker"]


def test_lookup_intents():
    assert retrieval.lookup_intent("what is my balance?") == "account_balance"
    assert retrieval.lookup_intent("current drawdown please") == "risk_status"
    assert retrieval.lookup_intent("any outages today?") == "recent_incidents"
    assert retrieval.lookup_intent("how does prop-firm mode work") is None
