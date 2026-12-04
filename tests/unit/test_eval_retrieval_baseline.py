"""The BM25 retrieval baseline for the eval harness: deterministic, no model, chat path untouched.

Run with: pytest --noconftest tests/unit/test_eval_retrieval_baseline.py
"""

from __future__ import annotations

import ast
from pathlib import Path

from ai.assistant import retrieval
from ai.evals import model_eval_set_v2 as v2
from ai.evals import retrieval_baseline as rb
from ai.evals.model_eval import run_suite

ROOT = Path(__file__).resolve().parents[2]
SUITE = v2.build_suite()
PK = [i for i in SUITE.for_split("held_out") if i.category == "platform_knowledge"]


def test_answerer_is_the_production_extractive_answer_without_the_learned_reranker(monkeypatch):
    seen = {}

    def fake_answer(question, *, reranker=None):
        seen["reranker"] = reranker
        return retrieval.RetrievalAnswer(False, "abstained", 0.0)

    monkeypatch.setattr(retrieval, "answer", fake_answer)
    assert rb.bm25_answerer("anything") == "abstained"
    assert isinstance(seen["reranker"], rb._NoRerank)
    assert rb._NoRerank().rerank((3, 1, 2)) == [3, 1, 2]


def test_baseline_run_is_deterministic_and_never_errors():
    a = run_suite(rb.bm25_answerer, SUITE, "held_out")
    b = run_suite(rb.bm25_answerer, SUITE, "held_out")
    assert rb.scores_by_category(a) == rb.scores_by_category(b)
    assert all(s.errors == 0 for s in a.categories.values())


def test_ungated_ranker_recall_is_measured_against_the_cited_section():
    r = rb.retrieval_recall(PK, k=5, root=ROOT, gated=False)
    assert r.n == 15 and r.hits + len(r.misses) == r.n
    assert r.recall >= 0.8  # measured 13/15 on 2026-12-04; a drop means the ranker or corpus changed


def test_recall_skips_items_with_no_retrieval_gold():
    tool_items = [i for i in SUITE.items if i.category == "tool_use_and_refusal"]
    assert rb.retrieval_recall(tool_items, root=ROOT, gated=False).n == 0
    assert rb.RecallResult(5, 0, 0, ()).recall == 0.0


def test_gated_recall_runs_against_the_quotable_corpus():
    r = rb.retrieval_recall(PK[:2], k=5, root=ROOT, gated=True)
    assert r.n == 2  # value depends on the licence approver and pins of this environment


def test_module_does_not_reach_into_the_chat_path_beyond_reading_it():
    src = (ROOT / "ai/evals/retrieval_baseline.py").read_text()
    tree = ast.parse(src)
    assigned = [t for n in ast.walk(tree) if isinstance(n, ast.Assign) for t in n.targets]
    assert not any(isinstance(t, ast.Attribute) and getattr(t.value, "id", "") == "retrieval" for t in assigned)
    for path in ("ai/assistant/service.py", "api/chat.py"):
        assert "retrieval_baseline" not in (ROOT / path).read_text()
