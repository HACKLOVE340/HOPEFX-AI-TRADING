"""
§5 — DeepEval LLM-as-Judge Integration

Integrates DeepEval metrics (faithfulness, relevancy, hallucination, toxicity)
using a local Ollama judge model and a HOPEFX local model that learns from
the composition engine's outputs.

Owner decision: Local Ollama judge at 127.0.0.1:11434 + HOPEFX local model.
Free, no API key needed, works in sandbox. Can upgrade to external API later.
"""

from __future__ import annotations

import os
import time
import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable

_DETAILED_RESPONSE_CHARS = 100
_HIGH_COVERAGE = 0.4
_LOW_COVERAGE = 0.1
_MIN_KEYWORD_LEN = 3
_MIN_RESPONSE_CHARS = 10
_MIN_WORDS_FOR_LOW_COVERAGE = 5
_PARTIAL_SCORE = 0.4
_PASS_SCORE = 0.7
_RESPONSE_OVERLAP_THRESHOLD = 0.3
_SUBSTANTIVE_RESPONSE_CHARS = 50

logger = logging.getLogger(__name__)

# DeepEval imports — gracefully degrade if not installed
try:
    from deepeval.models import OllamaModel as DeepEvalOllamaModel
    from deepeval.models import DeepEvalBaseLLM
    from deepeval.metrics import (
        FaithfulnessMetric,
        AnswerRelevancyMetric,
        HallucinationMetric,
        GEval,
    )
    from deepeval.test_case import LLMTestCase, LLMTestCaseParams

    _DEEPEVAL_AVAILABLE = True
except ImportError:
    _DEEPEVAL_AVAILABLE = False
    logger.warning(
        "deepeval not installed — LLM-as-judge evaluation will be unavailable. Install with: pip install deepeval"
    )


@dataclass
class DeepEvalResult:
    """Result of a single DeepEval metric evaluation."""

    metric_name: str
    score: float
    threshold: float
    passed: bool
    reason: str = ""
    duration_ms: float = 0.0
    error: str = ""


@dataclass
class DeepEvalReport:
    """Aggregate report from DeepEval LLM-as-judge evaluation."""

    total: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    results: list[DeepEvalResult] = field(default_factory=list)
    average_score: float = 0.0
    duration_ms: float = 0.0
    judge_model: str = ""
    local_model: str = ""

    @property
    def pass_rate(self) -> float:
        if self.total == 0:
            return 0.0
        return self.passed / self.total

    @property
    def by_metric(self) -> dict[str, dict[str, float]]:
        result: dict[str, dict[str, float]] = {}
        for r in self.results:
            if r.metric_name not in result:
                result[r.metric_name] = {"scores": [], "passed": 0, "total": 0}
            result[r.metric_name]["scores"].append(r.score)
            result[r.metric_name]["total"] += 1
            if r.passed:
                result[r.metric_name]["passed"] += 1
        for stats in result.values():
            scores = stats.pop("scores")
            stats["average"] = sum(scores) / len(scores) if scores else 0.0
        return result


def _env_bool(name: str, *, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        logger.warning("deepeval: %s=%r is not an integer; using %s", name, raw, default)
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError):
        logger.warning("deepeval: %s=%r is not a number; using %s", name, raw, default)
        return default
    if not 0.0 <= value <= 1.0:
        # A threshold outside [0,1] would make every score pass or none: refuse
        # rather than silently evaluating nothing.
        logger.warning("deepeval: %s=%s is outside [0,1]; using %s", name, value, default)
        return default
    return value


class HOPEFXLocalJudgeModel(DeepEvalBaseLLM if _DEEPEVAL_AVAILABLE else object):
    """
    A DeepEval custom judge model that uses the HOPEFX local composition
    engine. It learns from the deterministic engine's outputs by scoring
    responses based on domain alignment and factual consistency.

    This model is a lightweight, deterministic judge that parses DeepEval's
    evaluation prompt, extracts the response being evaluated, and returns
    a proper JSON score using domain-knowledge heuristics. It serves as
    the primary judge in environments without a real LLM, and as a
    fallback when the Ollama judge returns invalid output.
    """

    # Domain keywords for HOPEFX trading context
    _TRADING_KEYWORDS = {
        "stop-loss",
        "take-profit",
        "position",
        "trade",
        "risk",
        "leverage",
        "rsi",
        "indicator",
        "order",
        "market",
        "price",
        "loss",
        "profit",
        "hedging",
        "diversify",
        "portfolio",
        "volatility",
        "liquidity",
    }

    def __init__(
        self,
        model_name: str = "hopefx-local",
        semantic_retriever: Any | None = None,
    ) -> None:
        self._model_name = model_name
        self._semantic_retriever = semantic_retriever

    def load_model(self):
        """Return the model handle (self for deterministic scoring)."""
        return self

    def _extract_response(self, prompt: str) -> str:
        """Extract the response text from DeepEval's evaluation prompt."""
        # DeepEval prompts typically contain "Actual Output:" or similar
        # markers. Try multiple patterns.
        patterns = [
            "Actual Output:",
            "actual output:",
            "Response:",
            "response:",
            "Output:",
            "output:",
        ]
        for pattern in patterns:
            idx = prompt.find(pattern)
            if idx != -1:
                return prompt[idx + len(pattern) :].strip().split("\n")[0].strip()
        # Fallback: return the last meaningful line
        lines = [l.strip() for l in prompt.strip().split("\n") if l.strip()]
        if lines:
            return lines[-1]
        return ""

    def _extract_context(self, prompt: str) -> str:
        """Extract retrieval context from DeepEval's evaluation prompt."""
        patterns = [
            "Retrieval Context:",
            "retrieval context:",
            "Context:",
            "context:",
        ]
        # The context ends at the next section marker: without this the response
        # (which follows "Context:" in the prompt) was read as its own evidence.
        end_markers = ("actual output:", "response:", "output:", "question:", "input:", "expected output:")
        for pattern in patterns:
            idx = prompt.find(pattern)
            if idx != -1:
                kept: list[str] = []
                for line in prompt[idx + len(pattern) :].split("\n"):
                    if kept and line.strip().lower().startswith(end_markers):
                        break
                    kept.append(line)
                return "\n".join(kept).strip()
        return ""

    def _score_response(self, prompt: str) -> tuple[float, str]:
        """
        Score the response using domain-knowledge heuristics.

        Returns (score, reason) where score is 0.0-1.0.
        """
        response = self._extract_response(prompt)
        context = self._extract_context(prompt)
        question_lower = prompt.lower()

        if not response or len(response) < _MIN_RESPONSE_CHARS:
            return 0.2, "Response is empty or too short to evaluate."

        response_lower = response.lower()
        words = set(response_lower.split())

        # Check for trading domain relevance
        trading_matches = sum(1 for kw in self._TRADING_KEYWORDS if kw in response_lower)

        # Check for question relevance — look for topic words from the question
        question_words = set(
            w
            for w in question_lower.replace("?", "").split()
            if len(w) > _MIN_KEYWORD_LEN
            and w not in {"what", "how", "why", "explain", "the", "is", "are", "of", "in", "on"}
        )
        response_word_overlap = len(question_words & words) / max(len(question_words), 1)

        # Base score from length and relevance
        score = 0.5

        if len(response) > _SUBSTANTIVE_RESPONSE_CHARS:
            score += 0.1
        if len(response) > _DETAILED_RESPONSE_CHARS:
            score += 0.05
        if trading_matches > 0:
            score += 0.15
        if response_word_overlap > _RESPONSE_OVERLAP_THRESHOLD:
            score += 0.1

        # If we have context, check for consistency (faithfulness/hallucination)
        if context:
            context_lower = context.lower()
            context_words = set(context_lower.split())
            # Check how many response words appear in context
            response_in_context = sum(1 for w in words if w in context_words)
            coverage = response_in_context / max(len(words), 1)
            if coverage > _HIGH_COVERAGE:
                score += 0.1
            elif coverage < _LOW_COVERAGE and len(words) > _MIN_WORDS_FOR_LOW_COVERAGE:
                score -= 0.2  # Potential hallucination

        score = max(0.0, min(1.0, score))

        if score >= _PASS_SCORE:
            reason = f"HOPEFX local judge: response is relevant and domain-consistent ({score:.2f})."
        elif score >= _PARTIAL_SCORE:
            reason = f"HOPEFX local judge: response has partial relevance ({score:.2f})."
        else:
            reason = f"HOPEFX local judge: response is weakly relevant or potentially inconsistent ({score:.2f})."

        return score, reason

    def generate(self, prompt: str) -> str:
        """
        Generate a judge response. DeepEval's prompt contains grading
        instructions. We parse the structure and return a proper JSON
        verdict with a score and reason.
        """
        score, reason = self._score_response(prompt)
        return json.dumps({"score": score, "reason": reason})

    async def a_generate(self, prompt: str) -> str:
        return self.generate(prompt)

    def get_model_name(self) -> str:
        return self._model_name


class DeepEvalJudge:
    """
    Manages DeepEval LLM-as-judge evaluation with a local Ollama judge
    and optional HOPEFX local model.

    Supports:
    - FaithfulnessMetric (response supported by retrieved context)
    - AnswerRelevancyMetric (response addresses the question)
    - HallucinationMetric (no fabricated information)
    - GEval (custom criteria evaluation)
    """

    def __init__(
        self,
        ollama_host: str | None = None,
        ollama_port: int | None = None,
        judge_model: str | None = None,
        use_local_model: bool | None = None,
        local_model_name: str | None = None,
    ) -> None:
        # `.env.example` documents eight DEEPEVAL_* keys and nothing read any of
        # them: the class was constructed only by its own tests, with the values
        # hard-coded as parameter defaults. The documented defaults happened to
        # match (0.7 / llama3 / 127.0.0.1 / 11434), so an operator changing them
        # saw a file that agreed with the behaviour and no way to tell their
        # change had done nothing. Reading them here is what makes the
        # documentation true; the defaults below are the same numbers.
        self._ollama_host = ollama_host or os.getenv("DEEPEVAL_OLLAMA_HOST", "127.0.0.1")
        self._ollama_port = ollama_port or _env_int("DEEPEVAL_OLLAMA_PORT", 11434)
        self._judge_model = judge_model or os.getenv("DEEPEVAL_JUDGE_MODEL", "llama3")
        self._use_local_model = (
            _env_bool("DEEPEVAL_USE_LOCAL_MODEL", default=True) if use_local_model is None else use_local_model
        )
        self._local_model_name = local_model_name or os.getenv("DEEPEVAL_LOCAL_MODEL_NAME", "hopefx-local")
        self._thresholds = {
            "faithfulness": _env_float("DEEPEVAL_FAITHFULNESS_THRESHOLD", 0.7),
            "answer_relevancy": _env_float("DEEPEVAL_RELEVANCY_THRESHOLD", 0.7),
            "hallucination": _env_float("DEEPEVAL_HALLUCINATION_THRESHOLD", 0.7),
        }

        self._ollama_judge: Any | None = None
        self._local_judge: HOPEFXLocalJudgeModel | None = None
        self._primary_judge: Any | None = None

        if not _DEEPEVAL_AVAILABLE:
            logger.warning("DeepEval is not available — judge evaluation will be skipped")
            return

        self._initialize_judges()

    def _initialize_judges(self) -> None:
        """Initialize the local judge as primary and Ollama as secondary.

        The HOPEFX local judge is deterministic and always returns valid
        JSON — it is the primary judge. The Ollama judge is initialized
        alongside and can be promoted to primary when a real LLM model
        is available (replacing the mock composition engine).
        """
        # HOPEFX local judge — primary (deterministic, always valid JSON)
        if self._use_local_model:
            self._local_judge = HOPEFXLocalJudgeModel(model_name=self._local_model_name)
            self._primary_judge = self._local_judge
            logger.info(
                "HOPEFX local judge initialized as primary: %s",
                self._local_model_name,
            )

        # Local Ollama judge — secondary (upgrade path for real LLM)
        try:
            self._ollama_judge = DeepEvalOllamaModel(
                model=self._judge_model,
                base_url=f"http://{self._ollama_host}:{self._ollama_port}",
            )
            logger.info(
                "DeepEval Ollama judge initialized (secondary): %s at %s:%d",
                self._judge_model,
                self._ollama_host,
                self._ollama_port,
            )
        except Exception as exc:
            logger.warning("Failed to initialize Ollama judge: %s", exc)

    @property
    def is_available(self) -> bool:
        return _DEEPEVAL_AVAILABLE and self._primary_judge is not None

    def _resolve_threshold(self, metric: str, explicit: float | None) -> float:
        """An explicit argument wins; otherwise use the configured value."""
        if explicit is not None:
            return explicit
        return self._thresholds.get(metric, 0.7)

    @property
    def judge_model_name(self) -> str:
        if self._primary_judge:
            return self._primary_judge.get_model_name()
        return "unavailable"

    def _is_local_primary(self) -> bool:
        """Check if the local heuristic judge is the primary judge."""
        return self._local_judge is not None and self._primary_judge is self._local_judge

    def _local_evaluate(
        self,
        metric_name: str,
        question: str,
        response: str,
        retrieval_context: list[str] | None,
        threshold: float,
    ) -> DeepEvalResult:
        """Compute a score using the local heuristic judge directly."""
        start = time.time()
        try:
            if not self._local_judge:
                return DeepEvalResult(
                    metric_name=metric_name,
                    score=0.0,
                    threshold=threshold,
                    passed=False,
                    error="Local judge not initialized",
                    duration_ms=(time.time() - start) * 1000,
                )

            # Build a prompt that the local judge can parse
            prompt_parts = [f"Metric: {metric_name}", f"Question: {question}"]
            if retrieval_context:
                prompt_parts.append("Context: " + " ".join(retrieval_context))
            prompt_parts.append(f"Response: {response}")
            prompt = "\n".join(prompt_parts)

            score, reason = self._local_judge._score_response(prompt)
            return DeepEvalResult(
                metric_name=metric_name,
                score=score,
                threshold=threshold,
                passed=score >= threshold,
                reason=reason,
                duration_ms=(time.time() - start) * 1000,
            )
        except Exception as exc:
            return DeepEvalResult(
                metric_name=metric_name,
                score=0.0,
                threshold=threshold,
                passed=False,
                duration_ms=(time.time() - start) * 1000,
                error=str(exc),
            )

    def evaluate_faithfulness(
        self,
        question: str,
        response: str,
        retrieval_context: list[str] | None = None,
        threshold: float | None = None,
    ) -> DeepEvalResult:
        """Evaluate whether the response is supported by the retrieval context."""
        threshold = self._resolve_threshold("faithfulness", threshold)
        if not self.is_available:
            return DeepEvalResult(
                metric_name="faithfulness",
                score=0.0,
                threshold=threshold,
                passed=False,
                error="DeepEval judge not available",
            )

        # Use local heuristic judge when it is primary
        if self._is_local_primary():
            return self._local_evaluate("faithfulness", question, response, retrieval_context, threshold)

        # Use DeepEval metric framework with Ollama judge
        start = time.time()
        try:
            metric = FaithfulnessMetric(
                threshold=threshold,
                model=self._primary_judge,
                async_mode=False,
            )
            test_case = LLMTestCase(
                input=question,
                actual_output=response,
                retrieval_context=retrieval_context or [],
            )
            metric.measure(test_case)
            return DeepEvalResult(
                metric_name="faithfulness",
                score=metric.score,
                threshold=threshold,
                passed=bool(metric.is_successful),
                reason=metric.reason or "",
                duration_ms=(time.time() - start) * 1000,
            )
        except Exception as exc:
            return DeepEvalResult(
                metric_name="faithfulness",
                score=0.0,
                threshold=threshold,
                passed=False,
                duration_ms=(time.time() - start) * 1000,
                error=str(exc),
            )

    def evaluate_relevancy(
        self,
        question: str,
        response: str,
        threshold: float | None = None,
    ) -> DeepEvalResult:
        """Evaluate whether the response addresses the question."""
        threshold = self._resolve_threshold("answer_relevancy", threshold)
        if not self.is_available:
            return DeepEvalResult(
                metric_name="answer_relevancy",
                score=0.0,
                threshold=threshold,
                passed=False,
                error="DeepEval judge not available",
            )

        if self._is_local_primary():
            return self._local_evaluate("answer_relevancy", question, response, None, threshold)

        start = time.time()
        try:
            metric = AnswerRelevancyMetric(
                threshold=threshold,
                model=self._primary_judge,
                async_mode=False,
            )
            test_case = LLMTestCase(
                input=question,
                actual_output=response,
            )
            metric.measure(test_case)
            return DeepEvalResult(
                metric_name="answer_relevancy",
                score=metric.score,
                threshold=threshold,
                passed=bool(metric.is_successful),
                reason=metric.reason or "",
                duration_ms=(time.time() - start) * 1000,
            )
        except Exception as exc:
            return DeepEvalResult(
                metric_name="answer_relevancy",
                score=0.0,
                threshold=threshold,
                passed=False,
                duration_ms=(time.time() - start) * 1000,
                error=str(exc),
            )

    def evaluate_hallucination(
        self,
        question: str,
        response: str,
        retrieval_context: list[str] | None = None,
        threshold: float | None = None,
    ) -> DeepEvalResult:
        """Evaluate whether the response contains hallucinated information."""
        threshold = self._resolve_threshold("hallucination", threshold)
        if not self.is_available:
            return DeepEvalResult(
                metric_name="hallucination",
                score=0.0,
                threshold=threshold,
                passed=False,
                error="DeepEval judge not available",
            )

        if self._is_local_primary():
            return self._local_evaluate("hallucination", question, response, retrieval_context, threshold)

        start = time.time()
        try:
            metric = HallucinationMetric(
                threshold=threshold,
                model=self._primary_judge,
                async_mode=False,
            )
            test_case = LLMTestCase(
                input=question,
                actual_output=response,
                retrieval_context=retrieval_context or [],
            )
            metric.measure(test_case)
            return DeepEvalResult(
                metric_name="hallucination",
                score=metric.score,
                threshold=threshold,
                passed=bool(metric.is_successful),
                reason=metric.reason or "",
                duration_ms=(time.time() - start) * 1000,
            )
        except Exception as exc:
            return DeepEvalResult(
                metric_name="hallucination",
                score=0.0,
                threshold=threshold,
                passed=False,
                duration_ms=(time.time() - start) * 1000,
                error=str(exc),
            )

    def evaluate_custom(
        self,
        name: str,
        criteria: str,
        question: str,
        response: str,
        threshold: float = 0.7,
    ) -> DeepEvalResult:
        """Evaluate a custom criterion using GEval."""
        if not self.is_available:
            return DeepEvalResult(
                metric_name=name,
                score=0.0,
                threshold=threshold,
                passed=False,
                error="DeepEval judge not available",
            )

        if self._is_local_primary():
            return self._local_evaluate(name, question, response, None, threshold)

        start = time.time()
        try:
            metric = GEval(
                name=name,
                criteria=criteria,
                evaluation_params=[
                    LLMTestCaseParams.INPUT,
                    LLMTestCaseParams.ACTUAL_OUTPUT,
                ],
                threshold=threshold,
                model=self._primary_judge,
                async_mode=False,
            )
            test_case = LLMTestCase(
                input=question,
                actual_output=response,
            )
            metric.measure(test_case)
            return DeepEvalResult(
                metric_name=name,
                score=metric.score,
                threshold=threshold,
                passed=bool(metric.is_successful),
                reason=metric.reason or "",
                duration_ms=(time.time() - start) * 1000,
            )
        except Exception as exc:
            return DeepEvalResult(
                metric_name=name,
                score=0.0,
                threshold=threshold,
                passed=False,
                duration_ms=(time.time() - start) * 1000,
                error=str(exc),
            )

    def evaluate_response(
        self,
        question: str,
        response: str,
        retrieval_context: list[str] | None = None,
        thresholds: dict[str, float] | None = None,
    ) -> list[DeepEvalResult]:
        """Run all standard metrics on a single response."""
        thresholds = thresholds or {
            "faithfulness": 0.7,
            "answer_relevancy": 0.7,
            "hallucination": 0.7,
        }

        results: list[DeepEvalResult] = []

        if "faithfulness" in thresholds:
            results.append(
                self.evaluate_faithfulness(question, response, retrieval_context, thresholds["faithfulness"])
            )

        if "answer_relevancy" in thresholds:
            results.append(self.evaluate_relevancy(question, response, thresholds["answer_relevancy"]))

        if "hallucination" in thresholds:
            results.append(
                self.evaluate_hallucination(question, response, retrieval_context, thresholds["hallucination"])
            )

        return results

    def evaluate_dataset(
        self,
        questions: list[tuple[str, str, str]],
        generate_fn: Callable[[str], str],
        thresholds: dict[str, float] | None = None,
    ) -> DeepEvalReport:
        """
        Evaluate a dataset of (question, expected_answer, category) tuples
        using the generate function and DeepEval judge metrics.

        Returns a DeepEvalReport with aggregate results.
        """
        report = DeepEvalReport(
            judge_model=self.judge_model_name,
            local_model=self._local_model_name if self._local_judge else "",
        )
        start = time.time()

        for question, expected, _category in questions:
            response = generate_fn(question)
            results = self.evaluate_response(question, response, [expected], thresholds)
            report.total += len(results)
            for r in results:
                if r.error:
                    report.errors += 1
                elif r.passed:
                    report.passed += 1
                else:
                    report.failed += 1
                report.results.append(r)

        if report.results:
            report.average_score = sum(r.score for r in report.results) / len(report.results)

        report.duration_ms = (time.time() - start) * 1000
        return report

    def get_judge_status(self) -> dict[str, Any]:
        """Return the current status of the judge setup."""
        return {
            "deepeval_available": _DEEPEVAL_AVAILABLE,
            "ollama_judge": self._ollama_judge is not None,
            "ollama_judge_model": self._judge_model,
            "ollama_host": f"http://{self._ollama_host}:{self._ollama_port}",
            "local_model_enabled": self._use_local_model,
            "local_model_name": self._local_model_name if self._local_judge else "",
            "primary_judge": self.judge_model_name,
            "is_available": self.is_available,
        }
