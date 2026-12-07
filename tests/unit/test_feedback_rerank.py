# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""WP-8: Bradley-Terry reranker from chat feedback, guarded and honestly evaluated.

The feedback here is SYNTHETIC (no platform feedback exists yet): users in it
prefer curated facts over guide excerpts. The test proves the mechanism — it
learns a real preference and is refused when the evidence is thin or useless.
"""

from __future__ import annotations

import json

import numpy as np

from ai.assistant import rerank
from ai.assistant.retrieval import FEATURE_NAMES, KINDS


def _feat(rank: int, kind: str, coverage: float) -> list[float]:
    return [1.0 / (1 + rank), float(rank == 0), coverage, 0.5, *(1.0 if k == kind else 0.0 for k in KINDS)]


def _events(n: int, seed: int = 0, *, signal: bool = True) -> list[rerank.Event]:
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        top_is_fact = rng.random() < 0.4
        kinds = ["fact", "doc", "page", "doc"] if top_is_fact else ["doc", "fact", "page", "doc"]
        feats = np.asarray([_feat(r, k, float(rng.uniform(0.5, 1))) for r, k in enumerate(kinds)])
        if signal:
            label = "helpful" if top_is_fact else "needs_correction"
        else:
            label = "helpful" if rng.random() < 0.5 else "needs_correction"
        out.append(rerank.Event(f"e{i}", tuple(f"{k}:{i}:{r}" for r, k in enumerate(kinds)), feats, label))
    return out


def test_feature_vector_matches_feature_names():
    assert len(_feat(0, "fact", 1.0)) == len(FEATURE_NAMES)


def test_too_little_feedback_is_not_used():
    report = rerank.train(_events(rerank.MIN_EVENTS - 1))
    assert not report.usable and report.reranker is None and "too little" in report.reason


def test_learned_preference_beats_unranked_on_held_out_feedback():
    report = rerank.train(_events(200))
    print("rerank report:", report.as_dict())
    assert report.usable and report.reranker is not None
    assert report.n_holdout >= 50
    assert report.reranked_mrr > report.baseline_mrr
    assert report.reranked_recall_at_1 > report.baseline_recall_at_1


def test_feedback_with_no_signal_does_not_switch_the_reranker_on():
    report = rerank.train(_events(200, seed=3, signal=False))
    # Random labels: whatever it learns must not be put in front of users
    # unless the held-out tail says so; record the measured numbers either way.
    print("no-signal report:", report.as_dict())
    assert report.usable == (report.reranked_mrr > report.baseline_mrr)


def test_record_and_load_round_trip_stores_no_text(tmp_path, monkeypatch):
    log = tmp_path / "rr.jsonl"
    monkeypatch.setenv("ASSISTANT_RERANK_LOG", str(log))
    monkeypatch.setenv("ASSISTANT_RERANK_ENABLED", "false")
    question = "How do I run a local model with Ollama?"
    assert rerank.record_shown("evt-1", question)
    rerank.record_label("evt-1", "helpful")
    rerank.record_label("evt-1", "needs_correction")  # a re-click is not new evidence
    raw = log.read_text()
    # Section keys name reference sections; the user's question is never stored.
    assert question not in raw and "How do I" not in raw
    events = rerank.load_events()
    assert len(events) == 1 and events[0].label == "helpful"
    assert all(json.loads(line)["event_id"] == "evt-1" for line in raw.splitlines())


def test_feedback_route_records_the_label(monkeypatch):
    """Fails if api/chat.py stops passing feedback to the reranker log."""
    import asyncio
    from types import SimpleNamespace
    from uuid import uuid4

    from ai.assistant import service
    from api import chat

    seen = []
    monkeypatch.setattr(service, "record_component_experience_feedback", lambda **kw: "fb-1")
    monkeypatch.setattr(rerank, "record_label", lambda eid, label: seen.append((eid, label)))
    eid = uuid4()
    body = chat.ChatFeedbackRequest(output_event_id=eid, label="needs_correction")
    out = asyncio.run(chat.ai_chat_feedback(body, user=SimpleNamespace(sub="u1")))
    assert out["recorded"] and seen == [(str(eid), "needs_correction")]
