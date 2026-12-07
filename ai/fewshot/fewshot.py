# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Few-shot learning: a prototype classifier, example selection and episodic evaluation.

* ``PrototypeClassifier`` -- nearest-class-centroid over vectors (the
  prototypical-network decision rule, without a learned encoder). Fit on K
  labelled examples per class, predict by highest cosine to a prototype.
* ``select_examples`` -- picks the K most similar labelled examples for a query,
  for building a few-shot prompt; every example is fenced as untrusted data by
  ``build_prompt`` because example pools come from users.
* ``evaluate_episodes`` -- N-way K-shot episodes drawn with a seed, support and
  query sets disjoint, reported beside a majority-class baseline on the SAME
  queries. Nothing here has been run on platform data; numbers come only from
  what a caller passes in.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ai.fewshot.text import Vector, bow, centroid, cosine
from ai.guardrails.untrusted import guard

Embed = Callable[[str], Vector]


@dataclass(frozen=True)
class Example:
    text: str
    label: str


@dataclass(frozen=True)
class Prediction:
    label: str
    score: float
    scores: dict[str, float]


class PrototypeClassifier:
    def __init__(self, embed: Embed = bow) -> None:
        self._embed = embed
        self._prototypes: dict[str, Vector] = {}

    def fit(self, support: Sequence[Example]) -> PrototypeClassifier:
        if not support:
            raise ValueError("support set is empty")
        by_label: dict[str, list[Vector]] = {}
        for ex in support:
            if not ex.label.strip():
                raise ValueError("every support example needs a label")
            by_label.setdefault(ex.label, []).append(self._embed(ex.text))
        self._prototypes = {label: centroid(vecs) for label, vecs in by_label.items()}
        return self

    @property
    def labels(self) -> tuple[str, ...]:
        return tuple(sorted(self._prototypes))

    def predict(self, text: str) -> Prediction:
        if not self._prototypes:
            raise RuntimeError("classifier is not fitted")
        q = self._embed(text)
        scores = {label: cosine(q, proto) for label, proto in self._prototypes.items()}
        best = max(sorted(scores), key=lambda k: scores[k])
        return Prediction(best, scores[best], scores)


def select_examples(query: str, pool: Sequence[Example], k: int, *, embed: Embed = bow) -> list[Example]:
    """Top-k pool examples by similarity to ``query``; ties keep pool order."""
    if k <= 0:
        return []
    q = embed(query)
    ranked = sorted(enumerate(pool), key=lambda item: (-cosine(q, embed(item[1].text)), item[0]))
    return [ex for _, ex in ranked[:k]]


def build_prompt(instruction: str, examples: Sequence[Example], query: str) -> str:
    """Trusted instruction first; examples and query fenced as untrusted data."""
    parts = [instruction.strip()]
    for i, ex in enumerate(examples, 1):
        parts.append(guard(f"input: {ex.text}\nlabel: {ex.label}", f"fewshot-example-{i}").fenced)
    parts.append(guard(f"input: {query}", "fewshot-query").fenced)
    parts.append("label:")
    return "\n\n".join(parts)


@dataclass(frozen=True)
class EpisodeReport:
    episodes: int
    n_way: int
    k_shot: int
    queries: int
    accuracy: float
    majority_baseline: float


def evaluate_episodes(
    dataset: Sequence[Example],
    *,
    n_way: int,
    k_shot: int,
    n_query: int,
    episodes: int,
    seed: int = 0,
    embed: Embed = bow,
) -> EpisodeReport:
    """Seeded N-way K-shot evaluation; support and query never overlap."""
    by_label: dict[str, list[Example]] = {}
    for ex in dataset:
        by_label.setdefault(ex.label, []).append(ex)
    eligible = sorted(lab for lab, xs in by_label.items() if len(xs) >= k_shot + n_query)
    if len(eligible) < n_way:
        raise ValueError(f"need {n_way} labels with >= {k_shot + n_query} examples; have {len(eligible)}")
    rng = random.Random(seed)
    correct = majority_correct = total = 0
    for _ in range(episodes):
        labels = rng.sample(eligible, n_way)
        support: list[Example] = []
        queries: list[Example] = []
        for lab in labels:
            picked = rng.sample(by_label[lab], k_shot + n_query)
            support.extend(picked[:k_shot])
            queries.extend(picked[k_shot:])
        clf = PrototypeClassifier(embed).fit(support)
        majority = Counter(ex.label for ex in support).most_common(1)[0][0]
        for q in queries:
            total += 1
            correct += clf.predict(q.text).label == q.label
            majority_correct += majority == q.label
    return EpisodeReport(
        episodes=episodes,
        n_way=n_way,
        k_shot=k_shot,
        queries=total,
        accuracy=correct / total,
        majority_baseline=majority_correct / total,
    )
