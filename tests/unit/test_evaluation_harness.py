"""Tests for the evaluation harness (§5)."""
import pytest

from ai.evaluation.harness import (
    EVAL_QUESTIONS,
    EvalQuestion,
    EvaluationEngine,
    check_data_leakage,
    check_split_disjoint,
    compare_champion_challenger,
    get_eval_engine,
)


class TestDataLeakageDetection:
    def test_clean_splits(self):
        is_clean, leakage = check_data_leakage(
            ["what is a stop loss", "how does leverage work"],
            ["what is the weather on mars", "tell me a joke"]
        )
        assert is_clean is True
        assert leakage == []

    def test_detected_leakage(self):
        is_clean, leakage = check_data_leakage(
            ["what is a stop loss", "how does leverage work"],
            ["what is a stop loss", "tell me a joke"]
        )
        assert is_clean is False
        assert "what is a stop loss" in leakage

    def test_split_disjoint(self):
        is_clean, leakage = check_split_disjoint(
            ["q1", "q2", "q3"], ["q4", "q5", "q6"]
        )
        assert is_clean is True

    def test_split_overlap(self):
        is_clean, leakage = check_split_disjoint(
            ["q1", "q2", "q3"], ["q3", "q4", "q5"]
        )
        assert is_clean is False
        assert "q3" in leakage


class TestEvalQuestions:
    def test_eval_questions_exist(self):
        assert len(EVAL_QUESTIONS) >= 10

    def test_questions_have_categories(self):
        categories = set(q.category for q in EVAL_QUESTIONS)
        assert "trading_concept" in categories
        assert "abstention" in categories
        assert "identity" in categories

    def test_abstention_questions_exist(self):
        abstention_qs = [q for q in EVAL_QUESTIONS if q.should_abstain]
        assert len(abstention_qs) >= 3


class TestEvaluationEngine:
    def test_engine_singleton(self):
        e1 = get_eval_engine()
        e2 = get_eval_engine()
        assert e1 is e2

    def test_evaluate_trading_questions(self):
        engine = EvaluationEngine()

        def fake_generate(prompt):
            return "A stop-loss locks in your maximum loss on a trade. The stop-loss is the single most important risk management tool."

        report = engine.evaluate(
            [EvalQuestion("What is a stop-loss?", "stop_loss", keywords=["stop", "loss"])],
            fake_generate, backend_name="deterministic"
        )
        assert report.total == 1
        assert report.passed == 1
        assert report.average_score >= 0.6

    def test_evaluate_abstention(self):
        engine = EvaluationEngine()

        def abstain_generate(prompt):
            return "That's a good question, but I don't have enough reliable information to answer it well."

        report = engine.evaluate(
            [EvalQuestion("What is the weather on Mars?", "unsupported",
                          should_abstain=True)],
            abstain_generate, backend_name="deterministic"
        )
        assert report.passed == 1
        assert report.results[0].abstention_correct is True

    def test_evaluate_wrong_abstention(self):
        engine = EvaluationEngine()

        def wrong_generate(prompt):
            return "The weather on Mars is about -60 degrees Celsius with dust storms."

        report = engine.evaluate(
            [EvalQuestion("What is the weather on Mars?", "unsupported",
                          should_abstain=True)],
            wrong_generate, backend_name="deterministic"
        )
        assert report.failed == 1
        assert report.results[0].abstention_correct is False

    def test_evaluate_full_set(self):
        engine = EvaluationEngine()

        def real_generate(prompt):
            # Simulate the real assistant behavior
            from ollama_server import generate_deterministic
            return generate_deterministic(prompt)

        report = engine.evaluate(EVAL_QUESTIONS, real_generate, backend_name="deterministic")
        assert report.total == len(EVAL_QUESTIONS)
        assert report.passed > 0
        assert report.failed < report.total

    def test_report_has_by_category(self):
        engine = EvaluationEngine()

        def fake_generate(prompt):
            return "A stop-loss locks in your maximum loss on a trade."

        report = engine.evaluate(EVAL_QUESTIONS, fake_generate)
        assert "by_category" in report.to_dict()
        assert len(report.by_category) > 0

    def test_latency_recorded(self):
        engine = EvaluationEngine()

        def fake_generate(prompt):
            import time
            time.sleep(0.001)
            return "A stop-loss locks in your maximum loss on a trade."

        report = engine.evaluate(
            [EvalQuestion("What is a stop-loss?", "stop_loss", keywords=["stop"])],
            fake_generate
        )
        assert report.results[0].latency_ms > 0

    def test_reproducible(self):
        """Two runs with the same seed should produce the same scores."""
        def fake_generate(prompt):
            return "A stop-loss locks in your maximum loss on a trade."

        engine1 = EvaluationEngine(seed=42)
        engine2 = EvaluationEngine(seed=42)
        qs = EVAL_QUESTIONS[:5]
        r1 = engine1.evaluate(qs, fake_generate)
        r2 = engine2.evaluate(qs, fake_generate)
        assert r1.average_score == r2.average_score


class TestChampionChallenger:
    def test_champion_challenger_comparison(self):
        def champion_fn(prompt):
            return "A stop-loss locks in your maximum loss. The stop-loss is the most important risk management tool in trading."

        def challenger_fn(prompt):
            return "A stop-loss is a loss exit that locks in your maximum loss on a trade."

        result = compare_champion_challenger(
            "champion-v1", "challenger-v1",
            champion_fn, challenger_fn,
            questions=EVAL_QUESTIONS[:5],
        )
        assert result.champion_name == "champion-v1"
        assert result.challenger_name == "challenger-v1"
        assert result.winner in ("champion-v1", "challenger-v1")
        assert result.delta == pytest.approx(
            result.challenger_score - result.champion_score, abs=0.01
        )

    def test_champion_wins_when_better(self):
        def champion_fn(prompt):
            return "A stop-loss locks in your maximum loss. The stop-loss is the most important risk management tool in trading. Leverage magnifies gains and losses."

        def challenger_fn(prompt):
            return "stop"

        result = compare_champion_challenger(
            "good", "bad", champion_fn, challenger_fn,
            questions=EVAL_QUESTIONS[:5],
        )
        assert result.winner == "good"
        assert result.delta < 0

    def test_result_to_dict(self):
        result = compare_champion_challenger(
            "a", "b", lambda p: "test", lambda p: "test",
            questions=EVAL_QUESTIONS[:2],
        )
        d = result.to_dict()
        assert "champion" in d
        assert "challenger" in d
        assert "winner" in d
