"""Zero-shot classification from label descriptions, with abstention.

Covers ZeroShotClassifier: construction validation, classification with
lexical embeddings, abstention on low score / zero margin / tie, the
evaluate() coverage-vs-accuracy separation, and a custom embed callable.
"""

from __future__ import annotations

import pytest

from ai.fewshot.fewshot import Example
from ai.fewshot.zeroshot import (
    MIN_LABELS,
    ZeroShotClassifier,
    ZeroShotReport,
    ZeroShotResult,
    evaluate,
)

LABELS = {
    "greeting": "hello hi greeting welcome pleasantries",
    "farewell": "bye goodbye farewell leave ending",
}


# ── construction validation ──────────────────────────────────────────────


class TestConstruction:
    def test_needs_at_least_two_labels(self) -> None:
        with pytest.raises(ValueError, match="at least two"):
            ZeroShotClassifier({"only_one": "one label"})

    def test_every_label_needs_a_description(self) -> None:
        with pytest.raises(ValueError, match="description"):
            ZeroShotClassifier({"greeting": "ok", "farewell": "   "})

    def test_min_labels_constant_matches_behaviour(self) -> None:
        # The guard uses MIN_LABELS; assert the constant is what the code enforces.
        assert MIN_LABELS == 2


# ── classification ──────────────────────────────────────────────────────


class TestClassify:
    def test_answers_the_clearly_matching_label(self) -> None:
        clf = ZeroShotClassifier(LABELS)
        result = clf.classify("hello there, a warm greeting")
        assert result.label == "greeting"
        assert not result.abstained
        assert result.scores["greeting"] > result.scores["farewell"]

    def test_abstains_on_low_score(self) -> None:
        # A text with no lexical overlap pushes every score toward zero.
        clf = ZeroShotClassifier(LABELS, min_score=0.1)
        result = clf.classify("zzqq xvv wwx")
        assert result.label is None
        assert result.abstained

    def test_abstains_on_zero_margin_tie(self) -> None:
        # Identical descriptions produce identical scores → margin 0 → abstain.
        clf = ZeroShotClassifier(
            {"a": "same text", "b": "same text"}, min_score=0.0, min_margin=0.0
        )
        result = clf.classify("same text")
        assert result.label is None
        assert result.abstained
        assert result.scores["a"] == result.scores["b"]

    def test_abstains_below_min_margin(self) -> None:
        clf = ZeroShotClassifier(
            {"greeting": "hello hi greeting", "farewell": "bye goodbye leaving"},
            min_score=0.0,
            min_margin=0.5,
        )
        result = clf.classify("hi")
        # The margin between the two labels is small, so it abstains even
        # though the top score is not zero.
        assert result.label is None
        assert result.abstained

    def test_result_carries_all_scores(self) -> None:
        clf = ZeroShotClassifier(LABELS)
        result = clf.classify("hello")
        assert set(result.scores) == set(LABELS)
        assert isinstance(result, ZeroShotResult)


# ── evaluate ───────────────────────────────────────────────────────────


class TestEvaluate:
    def test_raises_on_empty(self) -> None:
        clf = ZeroShotClassifier(LABELS)
        with pytest.raises(ValueError, match="nothing to evaluate"):
            evaluate(clf, [])

    def test_reports_coverage_and_accuracy_separately(self) -> None:
        clf = ZeroShotClassifier(LABELS)
        examples = [
            Example("hello hi greeting", "greeting"),
            Example("bye goodbye farewell", "farewell"),
            Example("zzqq no overlap", "greeting"),  # will abstain
        ]
        report = evaluate(clf, examples)
        assert isinstance(report, ZeroShotReport)
        assert report.items == 3
        assert report.answered == 2  # the unrelated text abstained
        assert report.coverage == pytest.approx(2 / 3)
        # accuracy is on answered items only, so abstention cannot inflate it
        assert report.accuracy_on_answered == pytest.approx(1.0)

    def test_accuracy_none_when_nothing_answered(self) -> None:
        # High min_score forces every item to abstain.
        clf = ZeroShotClassifier(LABELS, min_score=1.1)
        examples = [Example("hello", "greeting")]
        report = evaluate(clf, examples)
        assert report.answered == 0
        assert report.coverage == 0.0
        assert report.accuracy_on_answered is None


# ── custom embed ───────────────────────────────────────────────────────


class TestCustomEmbed:
    def test_uses_caller_embed(self) -> None:
        # A deterministic embed that maps text to a one-hot vector by keyword.
        def embed(text: str) -> dict[str, float]:
            return {"greeting": 1.0 if "greet" in text else 0.0,
                    "farewell": 1.0 if "farewell" in text else 0.0}

        clf = ZeroShotClassifier(
            {"greeting": "greeting", "farewell": "farewell"}, embed=embed
        )
        assert clf.classify("a greeting").label == "greeting"
        assert clf.classify("a farewell").label == "farewell"
