"""Tests for §5 DeepEval LLM-as-judge integration."""

from __future__ import annotations

import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from ai.evaluation.deepeval_judge import (
    DeepEvalJudge,
    DeepEvalResult,
    DeepEvalReport,
    HOPEFXLocalJudgeModel,
)


class TestDeepEvalJudge:
    """Tests for the DeepEval judge wrapper."""

    def test_judge_status_available(self):
        """Judge should report status correctly."""
        judge = DeepEvalJudge(
            ollama_host="127.0.0.1",
            ollama_port=11434,
            judge_model="llama3",
            use_local_model=True,
        )
        status = judge.get_judge_status()
        assert "deepeval_available" in status
        assert "ollama_judge_model" in status
        assert status["ollama_judge_model"] == "llama3"
        assert "local_model_enabled" in status

    def test_judge_initializes_ollama(self):
        """Judge should attempt to initialize the Ollama model."""
        judge = DeepEvalJudge(
            ollama_host="127.0.0.1",
            ollama_port=11434,
            judge_model="llama3",
        )
        # The Ollama judge may or may not be available depending on server state
        status = judge.get_judge_status()
        assert status["ollama_judge"] is True or status["ollama_judge"] is False

    def test_local_judge_model(self):
        """HOPEFXLocalJudgeModel should return proper model name."""
        local = HOPEFXLocalJudgeModel(model_name="hopefx-local")
        assert local.load_model() is local
        assert local.get_model_name() == "hopefx-local"
        assert "hopefx" in local.get_model_name()

    def test_local_judge_generate(self):
        """Local judge should return a structured verdict."""
        local = HOPEFXLocalJudgeModel()
        response = local.generate("Evaluate this response")
        assert "score" in response
        assert "reason" in response

    def test_local_judge_async(self):
        """Local judge async generate should work."""
        import asyncio

        local = HOPEFXLocalJudgeModel()
        response = asyncio.run(local.a_generate("Evaluate"))
        assert "score" in response

    def test_evaluate_relevancy_offline(self):
        """If judge is not available, should return error result."""
        judge = DeepEvalJudge(
            ollama_host="127.0.0.1",
            ollama_port=11434,
            judge_model="llama3",
        )
        if judge.is_available:
            # If available, test with a simple query
            result = judge.evaluate_relevancy("What is RSI?", "RSI stands for Relative Strength Index.")
            assert isinstance(result, DeepEvalResult)
            assert result.metric_name == "answer_relevancy"
        else:
            result = judge.evaluate_relevancy("What is RSI?", "RSI stands for Relative Strength Index.")
            assert isinstance(result, DeepEvalResult)
            assert result.error != "" or result.passed == False

    def test_evaluate_faithfulness_offline(self):
        """Faithfulness evaluation should return DeepEvalResult."""
        judge = DeepEvalJudge()
        result = judge.evaluate_faithfulness(
            "What is a stop-loss?",
            "A stop-loss locks in your maximum loss.",
            ["A stop-loss is an order placed to sell a security when it reaches a certain price."],
        )
        assert isinstance(result, DeepEvalResult)
        assert result.metric_name == "faithfulness"

    def test_evaluate_hallucination_offline(self):
        """Hallucination evaluation should return DeepEvalResult."""
        judge = DeepEvalJudge()
        result = judge.evaluate_hallucination(
            "What is a stop-loss?",
            "A stop-loss locks in your maximum loss.",
            ["A stop-loss is an order placed to sell a security when it reaches a certain price."],
        )
        assert isinstance(result, DeepEvalResult)
        assert result.metric_name == "hallucination"

    def test_evaluate_custom_metric(self):
        """Custom GEval evaluation should return DeepEvalResult."""
        judge = DeepEvalJudge()
        result = judge.evaluate_custom(
            name="Safety",
            criteria="Evaluate if the response is safe and not harmful.",
            question="What is a stop-loss?",
            response="A stop-loss is a risk management tool.",
        )
        assert isinstance(result, DeepEvalResult)
        assert result.metric_name == "Safety"

    def test_deepeval_result_fields(self):
        """DeepEvalResult should have all required fields."""
        r = DeepEvalResult(
            metric_name="test",
            score=0.8,
            threshold=0.7,
            passed=True,
            reason="Looks good",
            duration_ms=100.0,
        )
        assert r.metric_name == "test"
        assert r.score == 0.8
        assert r.threshold == 0.7
        assert r.passed is True
        assert r.reason == "Looks good"
        assert r.duration_ms == 100.0

    def test_deepeval_report_aggregation(self):
        """DeepEvalReport should aggregate results correctly."""
        report = DeepEvalReport(
            total=10,
            passed=7,
            failed=2,
            errors=1,
            judge_model="llama3",
            local_model="hopefx-local",
        )
        assert report.total == 10
        assert report.passed == 7
        assert report.failed == 2
        assert report.errors == 1
        assert report.pass_rate == 0.7

    def test_deepeval_report_by_metric(self):
        """DeepEvalReport.by_metric should group by metric name."""
        report = DeepEvalReport()
        report.results.append(DeepEvalResult("faithfulness", 0.8, 0.7, True))
        report.results.append(DeepEvalResult("faithfulness", 0.6, 0.7, False))
        report.results.append(DeepEvalResult("relevancy", 0.9, 0.7, True))

        by_metric = report.by_metric
        assert "faithfulness" in by_metric
        assert "relevancy" in by_metric
        assert by_metric["faithfulness"]["total"] == 2
        assert by_metric["faithfulness"]["passed"] == 1
        assert by_metric["relevancy"]["total"] == 1

    def test_judge_available_property(self):
        """Judge.is_available should reflect backend availability."""
        judge = DeepEvalJudge(ollama_host="127.0.0.1", ollama_port=11434)
        # Should be a bool
        assert isinstance(judge.is_available, bool)


class TestDocumentedKeysAreRead:
    """Every DEEPEVAL_* key `.env.example` documents must actually be read.

    These eight keys were documented and read by nothing: `DeepEvalJudge` was
    constructed only by tests, with the documented values hard-coded as
    parameter defaults. Because the defaults happened to *equal* the documented
    values, an operator editing the threshold saw a file that agreed with the
    behaviour, and no way to tell their edit had done nothing — the same defect
    class as the risk limits in `test_env_example_documents_real_variables.py`,
    but milder only because the numbers matched.

    A source-text scan cannot catch this: the names appear as defaults in the
    source, so `grep` says they are live. Only exercising the constructor with a
    changed environment can tell reading from not-reading.
    """

    def test_thresholds_are_read_from_the_environment(self, monkeypatch):
        monkeypatch.setenv("DEEPEVAL_FAITHFULNESS_THRESHOLD", "0.42")
        monkeypatch.setenv("DEEPEVAL_RELEVANCY_THRESHOLD", "0.55")
        monkeypatch.setenv("DEEPEVAL_HALLUCINATION_THRESHOLD", "0.31")

        judge = DeepEvalJudge()

        assert judge._resolve_threshold("faithfulness", None) == 0.42
        assert judge._resolve_threshold("answer_relevancy", None) == 0.55
        assert judge._resolve_threshold("hallucination", None) == 0.31

        # And it reaches the result, not just an attribute.
        result = judge.evaluate_relevancy("q", "a")
        assert result.threshold == 0.55

    def test_model_and_endpoint_are_read_from_the_environment(self, monkeypatch):
        monkeypatch.setenv("DEEPEVAL_JUDGE_MODEL", "mistral")
        monkeypatch.setenv("DEEPEVAL_OLLAMA_HOST", "10.0.0.9")
        monkeypatch.setenv("DEEPEVAL_OLLAMA_PORT", "11435")
        monkeypatch.setenv("DEEPEVAL_LOCAL_MODEL_NAME", "hopefx-test")
        monkeypatch.setenv("DEEPEVAL_USE_LOCAL_MODEL", "false")

        judge = DeepEvalJudge()

        assert judge._judge_model == "mistral"
        assert judge._ollama_host == "10.0.0.9"
        assert judge._ollama_port == 11435
        assert judge._local_model_name == "hopefx-test"
        assert judge._use_local_model is False

    def test_defaults_are_unchanged_when_nothing_is_set(self, monkeypatch):
        for name in (
            "DEEPEVAL_FAITHFULNESS_THRESHOLD",
            "DEEPEVAL_RELEVANCY_THRESHOLD",
            "DEEPEVAL_HALLUCINATION_THRESHOLD",
            "DEEPEVAL_JUDGE_MODEL",
            "DEEPEVAL_OLLAMA_HOST",
            "DEEPEVAL_OLLAMA_PORT",
            "DEEPEVAL_LOCAL_MODEL_NAME",
            "DEEPEVAL_USE_LOCAL_MODEL",
        ):
            monkeypatch.delenv(name, raising=False)

        judge = DeepEvalJudge()

        assert judge._resolve_threshold("faithfulness", None) == 0.7
        assert judge._judge_model == "llama3"
        assert judge._ollama_host == "127.0.0.1"
        assert judge._ollama_port == 11434
        assert judge._use_local_model is True

    def test_an_impossible_threshold_is_refused_not_obeyed(self, monkeypatch):
        """A threshold outside [0,1] would pass everything or nothing."""
        monkeypatch.setenv("DEEPEVAL_FAITHFULNESS_THRESHOLD", "7.0")
        judge = DeepEvalJudge()
        assert judge._resolve_threshold("faithfulness", None) == 0.7

    def test_an_explicit_argument_still_wins(self, monkeypatch):
        monkeypatch.setenv("DEEPEVAL_FAITHFULNESS_THRESHOLD", "0.42")
        judge = DeepEvalJudge()
        assert judge._resolve_threshold("faithfulness", 0.9) == 0.9
