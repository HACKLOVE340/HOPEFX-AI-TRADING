# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Zero-shot classification from label descriptions, with abstention.

No labelled example is ever seen: each label is described in words, and a text
is assigned to the label whose description it is most similar to. Below
``min_score`` or within ``min_margin`` of the runner-up the classifier
ABSTAINS (label ``None``) rather than guessing. ``evaluate`` reports accuracy on
answered items and coverage separately, so abstention cannot inflate accuracy
silently. Similarity is lexical unless the caller supplies ``embed``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ai.fewshot.fewshot import Embed, Example
from ai.fewshot.text import bow, cosine


MIN_LABELS = 2


@dataclass(frozen=True)
class ZeroShotResult:
    label: str | None
    score: float
    scores: dict[str, float]
    abstained: bool


class ZeroShotClassifier:
    def __init__(
        self,
        label_descriptions: Mapping[str, str],
        *,
        min_score: float = 0.05,
        min_margin: float = 0.0,
        embed: Embed = bow,
    ) -> None:
        if len(label_descriptions) < MIN_LABELS:
            raise ValueError("zero-shot needs at least two labels")
        if any(not d.strip() for d in label_descriptions.values()):
            raise ValueError("every label needs a description")
        self._embed = embed
        self._labels = {lab: embed(f"{lab} {desc}") for lab, desc in label_descriptions.items()}
        self.min_score = min_score
        self.min_margin = min_margin

    def classify(self, text: str) -> ZeroShotResult:
        q = self._embed(text)
        scores = {lab: cosine(q, vec) for lab, vec in self._labels.items()}
        ranked = sorted(scores, key=lambda k: (-scores[k], k))
        best, second = ranked[0], ranked[1]
        margin = scores[best] - scores[second]
        # A tie is never answered; below the score floor or margin it abstains.
        abstain = scores[best] < self.min_score or margin == 0.0 or margin < self.min_margin
        return ZeroShotResult(None if abstain else best, scores[best], scores, abstain)


@dataclass(frozen=True)
class ZeroShotReport:
    items: int
    answered: int
    coverage: float
    accuracy_on_answered: float | None


def evaluate(clf: ZeroShotClassifier, labelled: Sequence[Example]) -> ZeroShotReport:
    if not labelled:
        raise ValueError("nothing to evaluate")
    answered = correct = 0
    for ex in labelled:
        r = clf.classify(ex.text)
        if r.label is None:
            continue
        answered += 1
        correct += r.label == ex.label
    return ZeroShotReport(
        items=len(labelled),
        answered=answered,
        coverage=answered / len(labelled),
        accuracy_on_answered=(correct / answered) if answered else None,
    )
