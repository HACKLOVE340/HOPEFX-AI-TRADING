"""``ai.evaluation.deepeval_judge`` with the ``deepeval`` package faked.

``deepeval`` is not installed in CI, so fake metric classes are injected into
the module namespace. This exercises (a) the deterministic local judge's
scoring rules, (b) the DeepEval-metric branch with a non-local primary judge,
(c) the error-to-result mapping and (d) dataset aggregation.
"""

from __future__ import annotations

import json

import pytest

from ai.evaluation import deepeval_judge as dj
from ai.evaluation.deepeval_judge import (
    DeepEvalJudge,
    DeepEvalReport,
    DeepEvalResult,
    HOPEFXLocalJudgeModel,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (
        "DEEPEVAL_OLLAMA_HOST",
        "DEEPEVAL_OLLAMA_PORT",
        "DEEPEVAL_JUDGE_MODEL",
        "DEEPEVAL_USE_LOCAL_MODEL",
        "DEEPEVAL_LOCAL_MODEL_NAME",
        "DEEPEVAL_FAITHFULNESS_THRESHOLD",
        "DEEPEVAL_RELEVANCY_THRESHOLD",
        "DEEPEVAL_HALLUCINATION_THRESHOLD",
    ):
        monkeypatch.delenv(name, raising=False)


# ── env helpers ─────────────────────────────────────────────────────────────


class TestEnvHelpers:
    def test_env_bool(self, monkeypatch):
        assert dj._env_bool("X_FLAG", default=True) is True
        monkeypatch.setenv("X_FLAG", "  ")
        assert dj._env_bool("X_FLAG", default=True) is True
        for v in ("1", "TRUE", "yes", "On"):
            monkeypatch.setenv("X_FLAG", v)
            assert dj._env_bool("X_FLAG", default=False) is True
        monkeypatch.setenv("X_FLAG", "nope")
        assert dj._env_bool("X_FLAG", default=True) is False

    def test_env_int(self, monkeypatch):
        assert dj._env_int("X_INT", 7) == 7
        monkeypatch.setenv("X_INT", "12.9")
        assert dj._env_int("X_INT", 7) == 12
        monkeypatch.setenv("X_INT", "abc")
        assert dj._env_int("X_INT", 7) == 7
        monkeypatch.setenv("X_INT", " ")
        assert dj._env_int("X_INT", 7) == 7

    def test_env_float_bounds(self, monkeypatch):
        assert dj._env_float("X_F", 0.7) == 0.7
        monkeypatch.setenv("X_F", "0.25")
        assert dj._env_float("X_F", 0.7) == 0.25
        monkeypatch.setenv("X_F", "1.5")
        assert dj._env_float("X_F", 0.7) == 0.7
        monkeypatch.setenv("X_F", "-0.1")
        assert dj._env_float("X_F", 0.7) == 0.7
        monkeypatch.setenv("X_F", "NaN-ish")
        assert dj._env_float("X_F", 0.7) == 0.7
        monkeypatch.setenv("X_F", "")
        assert dj._env_float("X_F", 0.4) == 0.4


# ── local judge model ───────────────────────────────────────────────────────


class TestLocalJudgeScoring:
    def setup_method(self):
        self.m = HOPEFXLocalJudgeModel()

    def test_extract_response_markers_and_fallback(self):
        assert self.m._extract_response("Q\nActual Output: hello world\nmore") == "hello world"
        assert self.m._extract_response("x\nresponse: lower case\nz") == "lower case"
        assert self.m._extract_response("first\n\n  last line  \n") == "last line"
        assert self.m._extract_response("   \n  ") == ""

    def test_extract_context(self):
        assert self.m._extract_context("a Retrieval Context: stuff here") == "stuff here"
        assert self.m._extract_context("a\ncontext: lower") == "lower"
        assert self.m._extract_context("nothing relevant") == ""

    def test_empty_or_short_response_scores_low(self):
        score, reason = self.m._score_response("Response: short")
        assert score == 0.2
        assert "too short" in reason
        assert self.m._score_response("") == (0.2, "Response is empty or too short to evaluate.")

    def test_relevant_detailed_trading_answer_passes(self):
        prompt = (
            "Question: what is a stop-loss in trading?\n"
            "Response: A stop-loss order limits risk on a trade by closing the position at a preset price level, "
            "which protects the portfolio from large loss during volatility."
        )
        score, reason = self.m._score_response(prompt)
        assert score == pytest.approx(0.9)
        assert "relevant and domain-consistent" in reason

    def test_plain_medium_answer_is_partial(self):
        prompt = "Question: tell me something about anything at all really please\nResponse: The weather is nice today"
        score, reason = self.m._score_response(prompt)
        assert score == 0.5
        assert "partial relevance" in reason

    def test_context_after_response_penalises_unsupported_and_rewards_supported(self):
        head = (
            "Question: tell me something about anything at all really please now\n"
            "Response: completely unrelated words appear here today\n"
        )
        unsupported, reason = self.m._score_response(head + "Context: alpha beta gamma")
        supported, _ = self.m._score_response(head + "Context: completely unrelated words appear here today")
        assert unsupported == pytest.approx(0.4)  # 0.5 + 0.1 overlap - 0.2 low coverage
        assert supported == pytest.approx(0.7)  # same, +0.1 coverage instead of -0.2
        assert supported > unsupported
        assert "weakly relevant" in reason

    # Regression: _extract_context returned everything after 'Context:', and _local_evaluate
    # puts 'Context:' BEFORE 'Response:', so the context contained the response itself and
    # hallucination/faithfulness ignored the retrieval context entirely (0.95 either way).
    def test_local_evaluate_scores_depend_on_the_retrieval_context(self, monkeypatch):
        monkeypatch.setattr(dj, "_DEEPEVAL_AVAILABLE", True)
        j = DeepEvalJudge(use_local_model=True)
        resp = "gold prices moved quietly through the session without any real drama today"
        supported = j.evaluate_hallucination("what happened to gold", resp, [resp])
        unrelated = j.evaluate_hallucination("what happened to gold", resp, ["zebra quantum banana kernel violin"])
        assert unrelated.score < supported.score

    def test_extracted_context_stops_before_the_response(self):
        prompt = "Metric: m\nQuestion: q\nContext: the evidence text\nResponse: the answer text"
        assert self.m._extract_context(prompt) == "the evidence text"
        assert "the answer text" not in self.m._extract_context(prompt)
        prompt = "Retrieval Context: ev one\nActual Output: out\n"
        assert self.m._extract_context(prompt) == "ev one"

    def test_generate_is_valid_json_and_async_matches(self):
        import asyncio

        prompt = "Question: x\nResponse: a sufficiently long but boring reply sentence."
        payload = json.loads(self.m.generate(prompt))
        assert set(payload) == {"score", "reason"}
        assert asyncio.run(self.m.a_generate(prompt)) == self.m.generate(prompt)


# ── judge wiring with a faked deepeval ─────────────────────────────────────


class FakeMetric:
    """Records construction; ``measure`` is controlled per test."""

    created: list = []
    score = 0.9
    is_successful = True
    reason = "fine"
    raises = None

    def __init__(self, **kw):
        self.kw = kw
        FakeMetric.created.append(self)

    def measure(self, case):
        self.case = case
        if FakeMetric.raises:
            raise FakeMetric.raises


def _metric_cls(name):
    return type(name, (FakeMetric,), {})


class FakeCase:
    def __init__(self, **kw):
        self.kw = kw


class FakeParams:
    INPUT = "input"
    ACTUAL_OUTPUT = "actual_output"


class FakeOllama:
    fail = False

    def __init__(self, model, base_url):
        if FakeOllama.fail:
            raise RuntimeError("no ollama")
        self.model, self.base_url = model, base_url


@pytest.fixture
def fake_deepeval(monkeypatch):
    FakeMetric.created = []
    FakeMetric.score, FakeMetric.is_successful, FakeMetric.reason, FakeMetric.raises = 0.9, True, "fine", None
    FakeOllama.fail = False
    monkeypatch.setattr(dj, "_DEEPEVAL_AVAILABLE", True)
    for name in ("FaithfulnessMetric", "AnswerRelevancyMetric", "HallucinationMetric", "GEval"):
        monkeypatch.setattr(dj, name, _metric_cls(name), raising=False)
    monkeypatch.setattr(dj, "LLMTestCase", FakeCase, raising=False)
    monkeypatch.setattr(dj, "LLMTestCaseParams", FakeParams, raising=False)
    monkeypatch.setattr(dj, "DeepEvalOllamaModel", FakeOllama, raising=False)


class ExternalJudge:
    def get_model_name(self):
        return "external-llm"


def external_judge(**kw):
    """A judge whose primary is a (fake) real LLM, not the local heuristic."""
    j = DeepEvalJudge(use_local_model=False, **kw)
    j._primary_judge = ExternalJudge()
    return j


class TestJudgeSetup:
    def test_unavailable_package_means_every_metric_reports_unavailable(self, monkeypatch):
        monkeypatch.setattr(dj, "_DEEPEVAL_AVAILABLE", False)
        j = DeepEvalJudge()
        assert j.is_available is False
        assert j.judge_model_name == "unavailable"
        for res in (
            j.evaluate_faithfulness("q", "r"),
            j.evaluate_relevancy("q", "r"),
            j.evaluate_hallucination("q", "r"),
            j.evaluate_custom("c", "crit", "q", "r"),
        ):
            assert res.passed is False and res.score == 0.0
            assert res.error == "DeepEval judge not available"

    def test_local_primary_and_ollama_secondary(self, fake_deepeval):
        j = DeepEvalJudge(ollama_host="h", ollama_port=1234, judge_model="m", local_model_name="loc")
        assert j.is_available is True
        assert j.judge_model_name == "loc"
        assert j._ollama_judge.base_url == "http://h:1234"
        status = j.get_judge_status()
        assert status["ollama_judge"] is True
        assert status["ollama_host"] == "http://h:1234"
        assert status["local_model_name"] == "loc"
        assert status["primary_judge"] == "loc"

    def test_ollama_failure_is_tolerated(self, fake_deepeval):
        FakeOllama.fail = True
        j = DeepEvalJudge()
        assert j._ollama_judge is None
        assert j.is_available is True  # local judge still primary

    def test_without_local_model_there_is_no_primary(self, fake_deepeval):
        j = DeepEvalJudge(use_local_model=False)
        assert j.is_available is False
        assert j.get_judge_status()["local_model_name"] == ""

    def test_env_can_disable_local_model(self, fake_deepeval, monkeypatch):
        monkeypatch.setenv("DEEPEVAL_USE_LOCAL_MODEL", "false")
        assert DeepEvalJudge()._use_local_model is False


class TestLocalEvaluation:
    def test_metrics_use_local_heuristic_and_thresholds(self, fake_deepeval, monkeypatch):
        monkeypatch.setenv("DEEPEVAL_HALLUCINATION_THRESHOLD", "0.95")
        j = DeepEvalJudge()
        q = "what is a stop-loss in trading?"
        r = "A stop-loss order limits risk on a trade by closing the position at a preset price level, protecting the portfolio."
        faith = j.evaluate_faithfulness(q, r, ["stop-loss order limits risk"])
        rel = j.evaluate_relevancy(q, r)
        hall = j.evaluate_hallucination(q, r, ["x"])
        custom = j.evaluate_custom("tone", "be nice", q, r, threshold=0.1)
        assert [x.metric_name for x in (faith, rel, hall, custom)] == [
            "faithfulness",
            "answer_relevancy",
            "hallucination",
            "tone",
        ]
        assert faith.threshold == 0.7 and hall.threshold == 0.95
        assert faith.passed is (faith.score >= 0.7)
        assert hall.passed is (hall.score >= 0.95)
        assert custom.passed is True and custom.threshold == 0.1
        assert faith.reason.startswith("HOPEFX local judge")
        assert faith.error == ""
        assert FakeMetric.created == []  # the metric framework was not used

    def test_local_judge_missing_is_reported(self, fake_deepeval):
        j = DeepEvalJudge()
        j._local_judge = None
        res = j._local_evaluate("m", "q", "r", None, 0.7)
        assert res.error == "Local judge not initialized" and res.passed is False

    def test_local_scoring_exception_is_captured(self, fake_deepeval, monkeypatch):
        j = DeepEvalJudge()

        def boom(prompt):
            raise RuntimeError("scorer broke")

        monkeypatch.setattr(j._local_judge, "_score_response", boom)
        res = j._local_evaluate("m", "q", "r", None, 0.7)
        assert (res.score, res.passed, res.error) == (0.0, False, "scorer broke")


class TestMetricFramework:
    def test_faithfulness_through_framework(self, fake_deepeval):
        j = external_judge()
        res = j.evaluate_faithfulness("q", "r", ["ctx"], threshold=0.5)
        (metric,) = FakeMetric.created
        assert metric.kw == {"threshold": 0.5, "model": j._primary_judge, "async_mode": False}
        assert metric.case.kw == {"input": "q", "actual_output": "r", "retrieval_context": ["ctx"]}
        assert (res.metric_name, res.score, res.passed, res.reason) == ("faithfulness", 0.9, True, "fine")

    def test_faithfulness_defaults_empty_context(self, fake_deepeval):
        external_judge().evaluate_faithfulness("q", "r")
        assert FakeMetric.created[0].case.kw["retrieval_context"] == []

    def test_relevancy_through_framework_unsuccessful(self, fake_deepeval):
        FakeMetric.score, FakeMetric.is_successful, FakeMetric.reason = 0.2, False, None
        res = external_judge().evaluate_relevancy("q", "r")
        assert (res.metric_name, res.score, res.passed, res.reason) == ("answer_relevancy", 0.2, False, "")
        assert "retrieval_context" not in FakeMetric.created[0].case.kw

    def test_hallucination_through_framework(self, fake_deepeval):
        res = external_judge().evaluate_hallucination("q", "r", ["c"], threshold=0.6)
        assert res.metric_name == "hallucination" and res.threshold == 0.6 and res.passed is True

    def test_custom_geval_through_framework(self, fake_deepeval):
        res = external_judge().evaluate_custom("tone", "be nice", "q", "r", threshold=0.8)
        metric = FakeMetric.created[0]
        assert metric.kw["name"] == "tone"
        assert metric.kw["criteria"] == "be nice"
        assert metric.kw["evaluation_params"] == ["input", "actual_output"]
        assert metric.kw["threshold"] == 0.8
        assert res.metric_name == "tone" and res.passed is True

    @pytest.mark.parametrize(
        "call",
        [
            lambda j: j.evaluate_faithfulness("q", "r"),
            lambda j: j.evaluate_relevancy("q", "r"),
            lambda j: j.evaluate_hallucination("q", "r"),
            lambda j: j.evaluate_custom("c", "crit", "q", "r"),
        ],
    )
    def test_framework_exception_becomes_error_result(self, fake_deepeval, call):
        FakeMetric.raises = RuntimeError("judge unreachable")
        res = call(external_judge())
        assert res.passed is False and res.score == 0.0
        assert res.error == "judge unreachable"
        assert res.duration_ms >= 0.0

    def test_judge_model_name_comes_from_primary(self, fake_deepeval):
        assert external_judge().judge_model_name == "external-llm"


class TestResponseAndDataset:
    def test_evaluate_response_default_runs_all_three(self, fake_deepeval):
        res = DeepEvalJudge().evaluate_response(
            "what is risk?", "Risk is the chance of losing money on a trade.", ["c"]
        )
        assert [r.metric_name for r in res] == ["faithfulness", "answer_relevancy", "hallucination"]

    def test_evaluate_response_honours_threshold_subset(self, fake_deepeval):
        res = DeepEvalJudge().evaluate_response(
            "q", "a reasonably long response sentence", None, {"answer_relevancy": 0.1}
        )
        assert [r.metric_name for r in res] == ["answer_relevancy"]
        assert res[0].threshold == 0.1

    def test_evaluate_dataset_aggregates_pass_fail_error(self, fake_deepeval):
        j = DeepEvalJudge()
        answers = {
            "good": "A stop-loss order limits risk on a trade by closing the position at a preset price level.",
            "bad": "no",
        }
        calls = []

        def gen(q):
            calls.append(q)
            return answers[q]

        report = j.evaluate_dataset(
            [("good", "expected stop-loss", "risk"), ("bad", "expected", "other")],
            gen,
            thresholds={"answer_relevancy": 0.7},
        )
        assert calls == ["good", "bad"]
        assert isinstance(report, DeepEvalReport)
        assert report.total == 2 and report.passed == 1 and report.failed == 1 and report.errors == 0
        assert report.pass_rate == 0.5
        assert report.judge_model == "hopefx-local" and report.local_model == "hopefx-local"
        assert report.average_score == pytest.approx(sum(r.score for r in report.results) / 2)
        assert report.by_metric["answer_relevancy"]["total"] == 2

    def test_evaluate_dataset_counts_errors(self, fake_deepeval, monkeypatch):
        j = DeepEvalJudge()
        monkeypatch.setattr(
            j,
            "evaluate_response",
            lambda q, r, ctx, th: [DeepEvalResult("m", 0.0, 0.7, False, error="boom")],
        )
        report = j.evaluate_dataset([("q", "e", "c")], lambda q: "a")
        assert (report.total, report.errors, report.passed, report.failed) == (1, 1, 0, 0)

    def test_empty_dataset_report(self, fake_deepeval):
        report = DeepEvalJudge().evaluate_dataset([], lambda q: "")
        assert report.total == 0 and report.pass_rate == 0.0 and report.average_score == 0.0

    def test_dataset_on_unavailable_judge_reports_all_as_errors(self, monkeypatch):
        monkeypatch.setattr(dj, "_DEEPEVAL_AVAILABLE", False)
        report = DeepEvalJudge().evaluate_dataset([("q", "e", "c")], lambda q: "answer")
        assert report.total == 3 and report.errors == 3 and report.passed == 0
        assert report.judge_model == "unavailable" and report.local_model == ""
