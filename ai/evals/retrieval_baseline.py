# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""A no-model baseline for the eval harness: the keyless assistant's BM25 retrieval.

Any language model scored on the frozen suite should beat this. It is
``ai.assistant.retrieval.answer`` used as a ``callable(prompt) -> str``, exactly
the extractive, cited answer (or abstention) the chat path returns when no model
is reachable, with the learned reranker switched OFF (``_NoRerank``) so the
number does not move with feedback files on disk. Nothing in the production chat
path is changed or imported into it; this module only imports from it.

* ``bm25_answerer(prompt)`` -- the callable for ``run_suite``.
* ``retrieval_recall(items, k)`` -- for platform_knowledge items, is the gold fact
  section (``model_eval_set_v2.retrieval_gold``) among the top ``k`` sections
  ``retrieval.retrieve`` returns? This measures the retriever, separately from
  whether the extracted sentences then pass a grader.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from ai.assistant import knowledge, retrieval
from ai.evals.fixtures_retrieval import fact_id
from ai.evals.model_eval import EvalItem


class _NoRerank:
    """Identity reranker: keeps BM25 order, so the baseline ignores feedback data."""

    def rerank(self, candidates):
        return list(candidates)


def bm25_answerer(prompt: str) -> str:
    return retrieval.answer(prompt, reranker=_NoRerank()).text


@dataclass(frozen=True)
class RecallResult:
    k: int
    n: int
    hits: int
    misses: tuple[str, ...]

    @property
    def recall(self) -> float:
        return self.hits / self.n if self.n else 0.0


def _section_id(c: retrieval.Candidate) -> str | None:
    return fact_id(c.section.heading) if c.kind == "fact" else None


def _ungated_top(question: str, k: int) -> list[str | None]:
    """Ranking only (nothing is quoted) over the corpus BEFORE the licence/pin gate."""
    pool = retrieval.ungated_corpus()
    kind_of = {id(sec): kind for kind, sec in pool}
    ranked = knowledge.rank(question, [sec for _, sec in pool], limit=k)
    return [fact_id(sec.heading) if kind_of.get(id(sec)) == "fact" else None for sec in ranked]


def retrieval_recall(
    items: Iterable[EvalItem], *, k: int = 5, root: Path | str = ".", gated: bool = True
) -> RecallResult:
    """``gated=True``: the corpus the chat path may quote (``retrieval.corpus()``, after the
    licence-approver and pin gate). ``gated=False``: the same ranker over every section,
    to measure the ranker separately from the gate."""
    from ai.evals.model_eval_set_v2 import retrieval_gold

    hits, misses, n = 0, [], 0
    for it in items:
        gold = retrieval_gold(it, root) if it.category == "platform_knowledge" else None
        if gold is None:
            continue
        n += 1
        got = [_section_id(c) for c in retrieval.retrieve(it.prompt, limit=k)] if gated else _ungated_top(it.prompt, k)
        if gold in got:
            hits += 1
        else:
            misses.append(it.id)
    return RecallResult(k, n, hits, tuple(misses))


def scores_by_category(result) -> dict[str, tuple[int, int]]:
    """``{category: (passed, n)}`` from a ``run_suite`` result."""
    return {c: (s.passed, s.n) for c, s in result.categories.items()}


__all__: Sequence[str] = ("RecallResult", "bm25_answerer", "retrieval_recall", "scores_by_category")
