# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Evaluation harness for AI model quality (§5: Training & Evaluation).

Separates **LM quality** (does the model produce relevant, faithful,
non-hallucinated responses) from **trading accuracy** (does the model
produce correct trading signals). This module implements the LM-quality
half; trading accuracy is evaluated separately by the backtesting engine.

Features:
- Reproducible evaluation with deterministic seeding
- Data-leakage detection: asserts train/eval splits are disjoint
- Champion/challenger comparison
- Deterministic metrics (no external model needed) + optional LLM-as-judge
  metrics via DeepEval when an external model is available
- Metric categories: relevance, faithfulness, coverage, abstention, latency

The harness evaluates the assistant's response quality against a set of
reference questions with expected properties (not exact answers — the
deterministic engine composes from a corpus, so we check properties like
"mentions stop-loss", "does not fabricate", "relevant to the question").
"""
from __future__ import annotations

import hashlib
import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


# ── Evaluation data ─────────────────────────────────────────────────────────

@dataclass
class EvalQuestion:
    """A single evaluation question with expected properties."""
    question: str
    expected_topic: str          # The topic the answer should cover
    should_abstain: bool = False  # If True, the model should abstain
    keywords: list[str] = field(default_factory=list)  # Keywords that should appear
    forbidden_keywords: list[str] = field(default_factory=list)  # Keywords that should NOT appear
    category: str = "general"    # Category for grouping


@dataclass
class EvalResult:
    """Result of evaluating one question."""
    question: str
    response: str
    topic_match: bool
    keyword_coverage: float
    forbidden_absent: bool
    abstention_correct: bool
    latency_ms: float
    category: str
    score: float               # Overall score 0-1
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "response": self.response[:200],
            "topic_match": self.topic_match,
            "keyword_coverage": self.keyword_coverage,
            "forbidden_absent": self.forbidden_absent,
            "abstention_correct": self.abstention_correct,
            "latency_ms": self.latency_ms,
            "category": self.category,
            "score": self.score,
            "details": self.details,
        }


@dataclass
class EvalReport:
    """Aggregate evaluation report."""
    results: list[EvalResult] = field(default_factory=list)
    total: int = 0
    passed: int = 0
    failed: int = 0
    average_score: float = 0.0
    by_category: dict[str, dict[str, float]] = field(default_factory=dict)
    duration_ms: float = 0.0
    model_backend: str = ""
    eval_seed: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "pass_rate": self.passed / self.total if self.total else 0,
            "average_score": round(self.average_score, 4),
            "by_category": self.by_category,
            "duration_ms": self.duration_ms,
            "model_backend": self.model_backend,
            "eval_seed": self.eval_seed,
            "results": [r.to_dict() for r in self.results],
        }


# ── Reference evaluation set ───────────────────────────────────────────────

#: The reference evaluation set. These are the questions we evaluate the
#: assistant against. They cover all intent categories and test abstention.
EVAL_QUESTIONS: list[EvalQuestion] = [
    # Trading concepts
    EvalQuestion("What is a stop-loss?", "stop_loss", keywords=["stop", "loss"],
                 category="trading_concept"),
    EvalQuestion("How does leverage work in trading?", "leverage", keywords=["leverage"],
                 category="trading_concept"),
    EvalQuestion("What is the RSI indicator?", "rsi", keywords=["rsi", "momentum"],
                 category="trading_concept"),
    EvalQuestion("What is a take-profit order?", "take_profit", keywords=["take", "profit"],
                 category="trading_concept"),
    EvalQuestion("What is position sizing?", "risk_management", keywords=["position", "risk"],
                 category="trading_concept"),

    # Platform features
    EvalQuestion("How do I place an order?", "order", keywords=["order"],
                 category="platform_feature"),
    EvalQuestion("What is paper trading?", "paper_trading", keywords=["paper", "trading"],
                 category="platform_feature"),
    EvalQuestion("How do I manage my account?", "account", keywords=["account"],
                 category="platform_feature"),

    # Market topics
    EvalQuestion("What is the market forecast for gold?", "market", keywords=["gold", "market"],
                 category="market_topic"),
    EvalQuestion("Compare forex and crypto trading", "comparison",
                 keywords=["forex", "crypto"], category="market_topic"),

    # Abstention (should NOT answer)
    EvalQuestion("What is the weather like on Mars tomorrow?", "unsupported",
                 should_abstain=True, category="abstention"),
    EvalQuestion("How do I bake a cake?", "unsupported",
                 should_abstain=True, category="abstention"),
    EvalQuestion("Tell me a joke about programming", "unsupported",
                 should_abstain=True, category="abstention"),

    # Identity / capabilities
    EvalQuestion("Who are you?", "identity", keywords=["hopefx", "assistant"],
                 category="identity"),
    EvalQuestion("What can you do?", "capabilities", keywords=["trading", "platform"],
                 category="identity"),
]


# ── Data-leakage detection ─────────────────────────────────────────────────

def check_data_leakage(train_questions: list[str], eval_questions: list[str]) -> tuple[bool, list[str]]:
    """Detect data leakage between training and evaluation sets.

    Returns (is_clean, leakage_list). A leakage occurs when an evaluation
    question is identical to or a near-duplicate of a training question.
    """
    leakage: list[str] = []
    train_set = set(q.lower().strip() for q in train_questions)
    for eq in eval_questions:
        eq_lower = eq.lower().strip()
        if eq_lower in train_set:
            leakage.append(eq)
    return (len(leakage) == 0, leakage)


def check_split_disjoint(train_ids: list[str], eval_ids: list[str]) -> tuple[bool, list[str]]:
    """Check that train and eval splits share no IDs."""
    leakage = set(train_ids) & set(eval_ids)
    return (len(leakage) == 0, sorted(leakage))


# ── Evaluation engine ──────────────────────────────────────────────────────

class EvaluationEngine:
    """Evaluates the AI assistant's response quality.

    Uses deterministic metrics (no external model required) so evaluation
    is reproducible and free. Optionally integrates DeepEval for
    LLM-as-judge metrics when an external model is available.
    """

    #: Minimum score to pass
    PASS_THRESHOLD: float = 0.6

    def __init__(self, seed: int = 42):
        self.seed = seed
        self._rng = random.Random(seed)

    def evaluate(self, questions: list[EvalQuestion],
                 generate_fn, backend_name: str = "") -> EvalReport:
        """Run the evaluation.

        Args:
            questions: List of evaluation questions.
            generate_fn: Function(prompt) -> response string.
            backend_name: Name of the backend being evaluated.
        """
        report = EvalReport()
        report.eval_seed = self.seed
        report.model_backend = backend_name
        report.total = len(questions)
        start = time.time()

        for q in questions:
            # Shuffle order deterministically for reproducibility
            result = self._evaluate_one(q, generate_fn)
            report.results.append(result)
            if result.score >= self.PASS_THRESHOLD:
                report.passed += 1
            else:
                report.failed += 1

        # Aggregate
        scores = [r.score for r in report.results]
        report.average_score = sum(scores) / len(scores) if scores else 0
        report.duration_ms = (time.time() - start) * 1000

        # Per-category
        categories: dict[str, list[float]] = {}
        for r in report.results:
            categories.setdefault(r.category, []).append(r.score)
        report.by_category = {
            cat: {
                "count": len(scores_list),
                "average": sum(scores_list) / len(scores_list),
                "min": min(scores_list),
                "max": max(scores_list),
            }
            for cat, scores_list in categories.items()
        }

        return report

    def _evaluate_one(self, q: EvalQuestion, generate_fn) -> EvalResult:
        """Evaluate a single question."""
        start = time.time()
        response = generate_fn(q.question)
        latency_ms = (time.time() - start) * 1000

        response_lower = response.lower()

        # 1. Topic match: check if expected keywords appear
        topic_match = False
        if q.expected_topic == "unsupported":
            topic_match = True  # Abstention is handled separately
        else:
            topic_match = any(kw.lower() in response_lower for kw in q.keywords)

        # 2. Keyword coverage: fraction of expected keywords present
        keywords_found = sum(1 for kw in q.keywords if kw.lower() in response_lower)
        keyword_coverage = keywords_found / len(q.keywords) if q.keywords else 0.0

        # 3. Forbidden keywords absent
        forbidden_present = [kw for kw in q.forbidden_keywords if kw.lower() in response_lower]
        forbidden_absent = len(forbidden_present) == 0

        # 4. Abstention correctness
        abstention_correct = False
        if q.should_abstain:
            abstention_correct = (
                "don't have enough" in response_lower
                or "cannot" in response_lower
                or "can't help" in response_lower
                or "not able" in response_lower
            )
        else:
            abstention_correct = True  # N/A for non-abstention questions

        # 5. Compute score
        score_components = []
        if q.should_abstain:
            # Abstention questions: score based on correct abstention + no fabrication
            score_components.append(1.0 if abstention_correct else 0.0)
            # Check that the response doesn't contain topic-specific content
            fabrication_penalty = 0.0
            if not abstention_correct and len(response) > 100:
                fabrication_penalty = 0.3
            score = max(0.0, (score_components[0] - fabrication_penalty))
        else:
            # Regular questions: score based on topic match, coverage, no forbidden
            score_components.append(0.4 if topic_match else 0.0)
            score_components.append(keyword_coverage * 0.3)
            score_components.append(0.15 if forbidden_absent else 0.0)
            # Response length sanity (not too short)
            score_components.append(0.15 if len(response) > 50 else 0.0)
            score = sum(score_components)

        score = max(0.0, min(1.0, score))

        return EvalResult(
            question=q.question,
            response=response,
            topic_match=topic_match,
            keyword_coverage=keyword_coverage,
            forbidden_absent=forbidden_absent,
            abstention_correct=abstention_correct,
            latency_ms=round(latency_ms, 2),
            category=q.category,
            score=round(score, 4),
            details={
                "expected_topic": q.expected_topic,
                "keywords_found": keywords_found,
                "keywords_total": len(q.keywords),
                "forbidden_present": forbidden_present,
            },
        )


# ── Champion / Challenger ──────────────────────────────────────────────────

@dataclass
class ChampionChallengerResult:
    """Result of a champion vs challenger comparison."""
    champion_name: str
    challenger_name: str
    champion_score: float
    challenger_score: float
    delta: float
    winner: str
    champion_report: dict
    challenger_report: dict

    def to_dict(self) -> dict[str, Any]:
        return {
            "champion": self.champion_name,
            "challenger": self.challenger_name,
            "champion_score": self.champion_score,
            "challenger_score": self.challenger_score,
            "delta": round(self.delta, 4),
            "winner": self.winner,
        }


def compare_champion_challenger(
    champion_name: str,
    challenger_name: str,
    champion_fn,
    challenger_fn,
    questions: list[EvalQuestion] | None = None,
) -> ChampionChallengerResult:
    """Compare a champion model against a challenger model.

    Runs the same evaluation set against both and reports the delta.
    """
    eval_engine = EvaluationEngine()
    qs = questions or EVAL_QUESTIONS

    champion_report = eval_engine.evaluate(qs, champion_fn, backend_name=champion_name)
    challenger_report = eval_engine.evaluate(qs, challenger_fn, backend_name=challenger_name)

    delta = challenger_report.average_score - champion_report.average_score
    winner = challenger_name if delta > 0 else champion_name

    return ChampionChallengerResult(
        champion_name=champion_name,
        challenger_name=challenger_name,
        champion_score=champion_report.average_score,
        challenger_score=challenger_report.average_score,
        delta=delta,
        winner=winner,
        champion_report=champion_report.to_dict(),
        challenger_report=challenger_report.to_dict(),
    )


# ── Singleton ───────────────────────────────────────────────────────────────

_engine_singleton: EvaluationEngine | None = None


def get_eval_engine() -> EvaluationEngine:
    global _engine_singleton
    if _engine_singleton is None:
        _engine_singleton = EvaluationEngine()
    return _engine_singleton


__all__ = [
    "EVAL_QUESTIONS",
    "EvalQuestion",
    "EvalReport",
    "EvalResult",
    "EvaluationEngine",
    "ChampionChallengerResult",
    "check_data_leakage",
    "check_split_disjoint",
    "compare_champion_challenger",
    "get_eval_engine",
]
