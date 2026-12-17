"""§VII–VIII — Fine-tuning pipeline and experience learning tests."""

from __future__ import annotations

import os
import tempfile

import pytest

from ai.learning.experience import (
    ExperienceLearningEngine,
    LessonCategory,
    OutcomeKind,
)
from ai.learning.finetune_pipeline import (
    DatasetCurator,
    DatasetManifest,
    DatasetSource,
    EvaluationGate,
    FineTuningPipeline,
    LoRAConfig,
    TrainingExample,
    TrainingState,
)


def _examples(n: int, verified: bool = True) -> list[TrainingExample]:
    return [
        TrainingExample(
            instruction=f"question {i}",
            response=f"answer {i}",
            source="test",
            source_id=f"s{i}",
            verified=verified,
        )
        for i in range(n)
    ]


def _manifest(n: int = 20, verified: bool = True) -> DatasetManifest:
    m = DatasetManifest(name="test_ds")
    m.examples = _examples(n, verified)
    m.sources["test"] = n
    m.compute_checksum()
    return m


class TestTrainingExample:
    def test_to_chat(self):
        ex = TrainingExample("q", "a", "src")
        chat = ex.to_chat()
        assert chat["messages"][0]["role"] == "user"
        assert chat["messages"][1]["content"] == "a"

    def test_to_text(self):
        assert "### Instruction" in TrainingExample("q", "a", "s").to_text()

    def test_provenance_kept(self):
        ex = TrainingExample("q", "a", "src", source_id="sid", verified=True)
        d = ex.to_dict()
        assert d["source"] == "src"
        assert d["verified"] is True


class TestDatasetManifest:
    def test_size_and_verified_ratio(self):
        m = _manifest(10, verified=True)
        assert m.size == 10
        assert m.verified_ratio == 1.0

    def test_mixed_verification(self):
        m = DatasetManifest(name="x")
        m.examples = _examples(5, True) + _examples(5, False)
        assert m.verified_ratio == 0.5

    def test_checksum_deterministic(self):
        a = _manifest(5)
        b = _manifest(5)
        assert a.checksum == b.checksum
        assert len(a.checksum) == 16

    def test_checksum_changes_with_content(self):
        a = _manifest(5)
        b = _manifest(6)
        assert a.checksum != b.checksum

    def test_split(self):
        m = _manifest(10)
        train, ev = m.split(0.2)
        assert len(train) == 8
        assert len(ev) == 2

    def test_split_empty(self):
        m = DatasetManifest(name="e")
        assert m.split() == ([], [])

    def test_to_jsonl(self):
        m = _manifest(3)
        lines = m.to_jsonl().split("\n")
        assert len(lines) == 3
        assert '"role": "user"' in lines[0]


class TestDatasetCurator:
    def test_validate_good_dataset(self):
        curator = DatasetCurator()
        ok, issues = curator.validate(_manifest(20))
        assert ok is True
        assert issues == []

    def test_validate_rejects_too_small(self):
        ok, issues = DatasetCurator().validate(_manifest(3))
        assert ok is False
        assert any("minimum" in i for i in issues)

    def test_validate_rejects_unverified(self):
        m = DatasetManifest(name="x")
        m.examples = _examples(20, verified=False)
        ok, issues = DatasetCurator().validate(m)
        assert ok is False
        assert any("Verified ratio" in i for i in issues)

    def test_validate_rejects_empty_fields(self):
        m = _manifest(20)
        m.examples.append(TrainingExample("", "a", "src", verified=True))
        m.examples.append(TrainingExample("q", "", "src", verified=True))
        ok, issues = DatasetCurator().validate(m)
        assert ok is False
        assert any("empty instruction" in i for i in issues)
        assert any("empty response" in i for i in issues)

    def test_validate_rejects_missing_provenance(self):
        m = _manifest(20)
        m.examples.append(TrainingExample("q", "a", "", verified=True))
        ok, issues = DatasetCurator().validate(m)
        assert ok is False
        assert any("provenance" in i for i in issues)

    def test_curate_from_knowledge_graph(self):
        from ai.memory.knowledge_graph import KnowledgeGraph

        kg = KnowledgeGraph()
        for i in range(12):
            kg.add_node(f"n{i}", "knowledge", f"fact {i}", f"detail {i}", verified=True)
        kg.add_node("unverified", "knowledge", "skip me", "c", verified=False)

        curator = DatasetCurator(knowledge_graph=kg)
        m = curator.curate_from_knowledge_graph("from_kg")
        # Only verified nodes become examples
        assert m.size == 12
        assert all(e.verified for e in m.examples)

    def test_curate_without_graph_is_empty(self):
        m = DatasetCurator().curate_from_knowledge_graph("empty")
        assert m.size == 0

    def test_add_examples_tracks_source(self):
        curator = DatasetCurator()
        m = DatasetManifest(name="x")
        curator.add_examples(m, _examples(3), DatasetSource.OPERATOR_CORRECTIONS)
        assert m.sources["operator_corrections"] == 3


class TestLoRAConfig:
    def test_defaults(self):
        cfg = LoRAConfig()
        assert cfg.r == 16
        assert cfg.quantization == "4bit"
        assert "q_proj" in cfg.target_modules

    def test_to_dict(self):
        d = LoRAConfig().to_dict()
        assert d["r"] == 16
        assert d["task_type"] == "CAUSAL_LM"


class TestFineTuningPipeline:
    def test_create_valid_job(self):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(20))
        assert job.state == TrainingState.CONFIGURED
        assert job.job_id == "j1"

    def test_create_job_rejects_bad_dataset(self):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(3))
        assert job.state == TrainingState.FAILED

    def test_generate_training_script_has_key_parts(self):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(20))
        script = pipe.generate_training_script(job)
        assert "SFTTrainer" in script
        assert "LoraConfig" in script
        assert "BitsAndBytesConfig" in script  # QLoRA path
        assert "j1" in script

    def test_script_without_quantization(self):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(20), LoRAConfig(quantization="none"))
        script = pipe.generate_training_script(job)
        assert "BitsAndBytesConfig" not in script

    @pytest.mark.parametrize("quantization", ["4bit", "8bit", "none"])
    def test_generated_script_is_valid_python(self, quantization):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(20), LoRAConfig(quantization=quantization))
        script = pipe.generate_training_script(job)
        # Must compile — a generated training script that is not valid
        # Python is a script nobody finds out about until the GPU is booked.
        compiled = compile(script, "<generated_training_script>", "exec")
        assert compiled.co_filename == "<generated_training_script>"
        assert compiled.co_names

    def test_evaluate_passing_adapter(self):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(20))
        report = pipe.evaluate_adapter(
            job,
            {
                "accuracy": 0.85,
                "faithfulness": 0.9,
                "hallucination_rate": 0.05,
                "domain_relevance": 0.88,
            },
            baseline_accuracy=0.85,
        )
        assert report.passed is True
        assert report.failures == []
        assert job.state == TrainingState.PASSED

    def test_evaluate_fails_on_low_accuracy(self):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(20))
        report = pipe.evaluate_adapter(
            job,
            {
                "accuracy": 0.3,
                "faithfulness": 0.9,
                "hallucination_rate": 0.05,
                "domain_relevance": 0.9,
            },
        )
        assert report.passed is False
        assert any("accuracy" in f for f in report.failures)
        assert job.state == TrainingState.FAILED

    def test_evaluate_fails_on_hallucination(self):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(20))
        report = pipe.evaluate_adapter(
            job,
            {
                "accuracy": 0.9,
                "faithfulness": 0.9,
                "hallucination_rate": 0.5,
                "domain_relevance": 0.9,
            },
        )
        assert report.passed is False

    def test_evaluate_fails_on_regression(self):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(20))
        report = pipe.evaluate_adapter(
            job,
            {
                "accuracy": 0.85,
                "faithfulness": 0.9,
                "hallucination_rate": 0.05,
                "domain_relevance": 0.9,
            },
            baseline_accuracy=0.95,
        )
        assert report.passed is False
        assert any("regression" in f for f in report.failures)

    def test_promotion_requires_owner_approval(self):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(20))
        pipe.evaluate_adapter(
            job,
            {
                "accuracy": 0.9,
                "faithfulness": 0.9,
                "hallucination_rate": 0.05,
                "domain_relevance": 0.9,
            },
        )
        assert pipe.promote_adapter(job, owner_approved=False) is False
        assert job.state == TrainingState.PASSED
        assert pipe.promote_adapter(job, owner_approved=True) is True
        assert job.state == TrainingState.PROMOTED

    def test_request_promotion_flags_approval_needed(self):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(20))
        pipe.evaluate_adapter(
            job,
            {
                "accuracy": 0.9,
                "faithfulness": 0.9,
                "hallucination_rate": 0.05,
                "domain_relevance": 0.9,
            },
        )
        req = pipe.request_promotion(job)
        assert req["requires_owner_approval"] is True
        assert req["approved"] is False

    def test_request_promotion_blocked_when_failed(self):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(20))
        pipe.evaluate_adapter(
            job, {"accuracy": 0.1, "faithfulness": 0.1, "hallucination_rate": 0.9, "domain_relevance": 0.1}
        )
        req = pipe.request_promotion(job)
        assert req["approved"] is False
        assert "must be 'passed'" in req["reason"]

    def test_rollback(self):
        pipe = FineTuningPipeline()
        job = pipe.create_job("j1", _manifest(20))
        pipe.evaluate_adapter(
            job,
            {
                "accuracy": 0.9,
                "faithfulness": 0.9,
                "hallucination_rate": 0.05,
                "domain_relevance": 0.9,
            },
        )
        pipe.promote_adapter(job, owner_approved=True)
        assert pipe.rollback_adapter(job, "regression found") is True
        assert job.state == TrainingState.REJECTED

    def test_export_dataset(self):
        pipe = FineTuningPipeline()
        m = _manifest(5)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "ds.jsonl")
            pipe.export_dataset(m, path)
            assert os.path.exists(path)
            with open(path) as f:
                assert len(f.read().strip().split("\n")) == 5

    def test_get_and_list_jobs(self):
        pipe = FineTuningPipeline()
        pipe.create_job("j1", _manifest(20))
        pipe.create_job("j2", _manifest(20))
        assert pipe.get_job("j1") is not None
        assert len(pipe.list_jobs()) == 2

    def test_gate_thresholds_configurable(self):
        pipe = FineTuningPipeline(gates=EvaluationGate(min_accuracy=0.99))
        job = pipe.create_job("j1", _manifest(20))
        report = pipe.evaluate_adapter(
            job,
            {
                "accuracy": 0.95,
                "faithfulness": 0.99,
                "hallucination_rate": 0.0,
                "domain_relevance": 0.99,
            },
        )
        assert report.passed is False


class TestExperienceLearning:
    def test_record_success_outcome(self):
        e = ExperienceLearningEngine()
        o = e.record_outcome("m1", "obj", OutcomeKind.SUCCESS, findings_count=3)
        assert o.kind == OutcomeKind.SUCCESS
        assert e.outcome_count == 1

    def test_record_outcome_with_lessons(self):
        e = ExperienceLearningEngine()
        o = e.record_outcome(
            "m1",
            "obj",
            OutcomeKind.FAILURE,
            lessons=[(LessonCategory.TIMING, "check freshness first", "data was stale")],
        )
        assert len(o.lessons) == 1
        assert e.lesson_count == 1

    def test_lesson_reinforcement(self):
        e = ExperienceLearningEngine()
        e.record_outcome("m1", "o", OutcomeKind.FAILURE, lessons=[(LessonCategory.DATA, "verify source", "d")])
        first = e.get_lessons()[0]
        conf_before = first.confidence
        e.record_outcome("m2", "o", OutcomeKind.FAILURE, lessons=[(LessonCategory.DATA, "verify source", "d")])
        assert e.lesson_count == 1  # reinforced, not duplicated
        assert e.get_lessons()[0].confidence > conf_before
        assert e.get_lessons()[0].occurrences == 2

    def test_playbook_success_counting(self):
        e = ExperienceLearningEngine()
        e.add_playbook_entry("stale market data", "refresh before analysis", True)
        e.add_playbook_entry("stale market data", "refresh before analysis", True)
        e.add_playbook_entry("stale market data", "refresh before analysis", False)
        entries = e.recommended_playbook("stale market data")
        assert len(entries) == 1
        assert entries[0].success_count == 2
        assert entries[0].failure_count == 1

    def test_reliability_score(self):
        e = ExperienceLearningEngine()
        e.add_playbook_entry("situation x", "approach one", True)
        e.add_playbook_entry("situation x", "approach one", False)
        entry = list(e.recommended_playbook("situation x", min_reliability=0.0))[0]
        assert entry.reliability == 0.5

    def test_known_failure_modes(self):
        e = ExperienceLearningEngine()
        e.add_playbook_entry("broker connection", "retry immediately", False)
        e.add_playbook_entry("broker connection", "check status first", True)
        failures = e.known_failure_modes("broker connection")
        assert len(failures) == 1
        assert failures[0].approach == "retry immediately"

    def test_feedback_recorded(self):
        e = ExperienceLearningEngine()
        fb = e.record_feedback(
            "research_agent", "wrong answer", "right answer", reason="operator correction", verified=True
        )
        assert fb.verified is True
        examples = e.feedback_training_examples(verified_only=True)
        assert len(examples) == 1
        assert examples[0]["response"] == "right answer"

    def test_unverified_feedback_excluded(self):
        e = ExperienceLearningEngine()
        e.record_feedback("a", "o", "c", verified=False)
        assert e.feedback_training_examples(verified_only=True) == []
        assert len(e.feedback_training_examples(verified_only=False)) == 1

    def test_lesson_promotion_requires_confidence(self):
        e = ExperienceLearningEngine(min_promotion_confidence=0.9)
        e.record_outcome("m", "o", OutcomeKind.FAILURE, lessons=[(LessonCategory.SAFETY, "check limits", "d")])
        lesson = e.get_lessons()[0]
        assert e.promote_lesson(lesson.lesson_id) is False  # conf starts at 0.5

    def test_promotable_lessons_grows_with_reinforcement(self):
        e = ExperienceLearningEngine(min_promotion_confidence=0.7)
        for _ in range(4):
            e.record_outcome("m", "o", OutcomeKind.FAILURE, lessons=[(LessonCategory.SAFETY, "check limits", "d")])
        assert len(e.promotable_lessons()) >= 1

    def test_promote_lesson(self):
        e = ExperienceLearningEngine(min_promotion_confidence=0.7)
        for _ in range(4):
            e.record_outcome("m", "o", OutcomeKind.FAILURE, lessons=[(LessonCategory.SAFETY, "check limits", "d")])
        lesson = e.promotable_lessons()[0]
        assert e.promote_lesson(lesson.lesson_id) is True
        assert e.promotable_lessons() == []

    def test_get_lessons_by_category(self):
        e = ExperienceLearningEngine()
        e.record_outcome(
            "m",
            "o",
            OutcomeKind.FAILURE,
            lessons=[
                (LessonCategory.SAFETY, "s", "d"),
                (LessonCategory.TIMING, "t", "d"),
            ],
        )
        assert len(e.get_lessons(LessonCategory.SAFETY)) == 1

    def test_stats(self):
        e = ExperienceLearningEngine()
        e.record_outcome("m1", "o", OutcomeKind.SUCCESS)
        e.record_outcome("m2", "o", OutcomeKind.FAILURE)
        stats = e.get_stats()
        assert stats["outcomes"] == 2
        assert stats["success_rate"] == 0.5
        assert stats["outcome_kinds"]["success"] == 1

    def test_empty_stats_safe(self):
        stats = ExperienceLearningEngine().get_stats()
        assert stats["outcomes"] == 0
        assert stats["success_rate"] == 0.0
        assert stats["avg_lesson_confidence"] == 0.0
