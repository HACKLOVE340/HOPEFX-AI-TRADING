"""ai/compute (GPU plan, inference optimisation, edge budget), ai/perception, ml/governed_training."""

from __future__ import annotations

import hashlib
import importlib.util
from datetime import UTC, datetime

import numpy as np
import pytest

from ai.compute import edge, gpu_scheduler, inference_opt
from ai.knowledge import Asset, AssetState, LicenceReview, Source, SourceType
from ai.perception.contract import (
    Label,
    PerceptionContractError,
    PerceptionRegistry,
    PerceptionRequest,
    PerceptionTask,
    PerceptionUnavailable,
)
from ai.perception.tracking import IouKalmanTracker, iou
from ai.vision.contract import ImageInput
from ml.experiment_tracker import ExperimentStore
from ml.governed_training import (
    CAPABILITIES,
    DatasetNotTrainable,
    GovernedRunConfig,
    RunConfigError,
    TrainerUnavailable,
    run_governed,
)

# ---------------- GPU scheduling ----------------


def test_gpu_plan_best_fit_priority_queue_and_refusal():
    gpus = [gpu_scheduler.Gpu("g0", 24), gpu_scheduler.Gpu("g1", 80)]
    jobs = [
        gpu_scheduler.GpuJob("small", 10),
        gpu_scheduler.GpuJob("big", 70, priority=5),
        gpu_scheduler.GpuJob("huge", 100),
        gpu_scheduler.GpuJob("mid", 20),
        gpu_scheduler.GpuJob("late", 15),
    ]
    p = gpu_scheduler.plan(gpus, jobs)
    assert p.placements["big"] == "g1"  # high priority first, only g1 fits
    assert p.placements["mid"] == "g0"  # best fit: 24-20 leaves less than 10 free on g1
    assert "huge" in p.refused and "late" in p.queued
    assert p.executed is False
    assert all(v >= 0 for v in p.free_gb.values())
    assert 0 < p.utilisation(gpus) <= 1
    with pytest.raises(gpu_scheduler.SchedulingError):
        gpu_scheduler.plan([], jobs)


# ---------------- inference optimisation ----------------


def _model(X):
    W = np.linspace(-1, 1, X.shape[1] * 8).reshape(X.shape[1], 8)
    return 1 / (1 + np.exp(-np.tanh(X @ W).sum(axis=1)))


def test_batching_report_is_measured_and_identical():
    X = np.random.default_rng(0).normal(size=(300, 16))
    r = inference_opt.measure_batching(_model, X)
    assert r.outputs_identical and r.rows == 300 and r.per_row_s > 0 and r.batched_s > 0
    assert r.speedup > 1  # per-row python loop is slower than one vectorised call


def test_cache_hits_and_eviction():
    calls = []
    c = inference_opt.CachedPredictor(lambda x: calls.append(1) or _model(x), maxsize=2)
    a, b, d = (np.full((1, 4), v) for v in (1.0, 2.0, 3.0))
    c(a)
    c(a)
    assert c.hits == 1 and len(calls) == 1
    c(b)
    c(d)  # evicts a
    c(a)
    assert len(calls) == 4 and c.hit_rate == pytest.approx(1 / 5)


def test_early_exit_reports_exit_rate_and_agreement():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(500, 4))

    def expensive(Z):
        return 1 / (1 + np.exp(-3 * Z[:, 0]))

    def cheap(Z):
        return 1 / (1 + np.exp(-3 * Z[:, 0] - 0.3 * Z[:, 1]))

    r = inference_opt.early_exit(cheap, expensive, X, threshold=0.9)
    assert 0.2 < r.exit_rate < 1 and r.agreement_with_expensive > 0.95
    r1 = inference_opt.early_exit(cheap, expensive, X, threshold=1.0)
    assert r1.exit_rate == 0 and r1.agreement_with_expensive == 1.0


# ---------------- edge ----------------


def _fwd(w, x):
    return np.tanh(x @ w["l1"]) @ w["l2"]


def test_edge_package_within_and_over_budget():
    rng = np.random.default_rng(0)
    w = {"l1": rng.normal(size=(16, 64)), "l2": rng.normal(size=(64, 2))}
    x = rng.normal(size=(8, 16))
    pkg = edge.package_for_edge(w, _fwd, x, edge.EdgeBudget(max_bytes=10_000, max_latency_ms=50))
    assert pkg.size_bytes < pkg.original_bytes / 3 and pkg.rel_l2_error < 0.05
    with pytest.raises(edge.BudgetExceeded) as e:
        edge.package_for_edge(w, _fwd, x, edge.EdgeBudget(max_bytes=100, max_latency_ms=50))
    assert "size" in e.value.breaches


@pytest.mark.skipif(importlib.util.find_spec("onnx") is not None, reason="onnx installed")
def test_onnx_export_refuses_without_onnx():
    with pytest.raises(edge.EdgeExportUnavailable):
        edge.export_onnx({})


# ---------------- governed training contracts ----------------

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _asset(aid: str, training: bool = True) -> Asset:
    src = Source(
        id=f"src-{aid}",
        provider="p",
        canonical_url="https://example.invalid",
        source_type=list(SourceType)[0],
        owner="o",
        retrieval_allowed=True,
        training_allowed=training,
        licence_review_status=LicenceReview.APPROVED,
    )
    return Asset(aid, src, hashlib.sha256(aid.encode()).hexdigest(), None, None, T0, state=AssetState.APPROVED)


GOOD_PARAMS = {
    "pretraining": {"token_budget": 10**9, "context_length": 2048, "n_params": 10**8},
    "instruction_tuning": {"format": "chat", "max_seq_len": 1024, "eval_split_id": "ev@1"},
    "qlora": {"bits": 4, "quant_type": "nf4", "r": 8, "double_quant": True},
    "reinforcement_finetuning": {"grader_id": "g1", "kl_coef": 0.05, "algorithm": "grpo"},
    "image_generation": {"resolution": 512, "kind": "diffusion", "watermark": True},
    "video_generation": {"resolution": 256, "frames": 16, "fps": 8, "watermark": True},
    "video_model": {"frames": 16, "task": "classification"},
}

BAD_PARAMS = {
    "qlora": {"bits": 8, "quant_type": "nf4", "r": 8, "double_quant": True},
    "reinforcement_finetuning": {"grader_id": "g1", "kl_coef": 0.05, "algorithm": "grpo", "grader_is_policy": True},
    "image_generation": {"resolution": 512, "kind": "diffusion", "watermark": False},
    "instruction_tuning": {"format": "chat", "max_seq_len": 1024},
}


def _cfg(cap, **kw):
    base = dict(
        capability=cap,
        base_model_id="toy/base",
        datasets=(("ds@1", _asset("a1")),),
        author="alice",
        git_commit="abc1234",
        params=GOOD_PARAMS[cap],
    )
    base.update(kw)
    return GovernedRunConfig(**base)


def test_every_capability_is_covered():
    assert set(GOOD_PARAMS) == set(CAPABILITIES)


@pytest.mark.parametrize("cap", sorted(CAPABILITIES))
def test_refuses_here_and_records_nothing(cap, tmp_path):
    store = ExperimentStore(tmp_path / "e.jsonl")
    with pytest.raises(TrainerUnavailable):
        run_governed(_cfg(cap), store)
    with pytest.raises(TrainerUnavailable):  # injecting a trainer does not bypass availability
        run_governed(_cfg(cap), store, trainer=lambda c: ({"x": 1.0}, []))
    assert not store.path.exists() or store.path.read_text().strip() == ""


@pytest.mark.parametrize("cap", sorted(BAD_PARAMS))
def test_capability_specific_validation(cap, tmp_path):
    with pytest.raises(RunConfigError):
        run_governed(_cfg(cap, params=BAD_PARAMS[cap]), ExperimentStore(tmp_path / "e.jsonl"))


def test_untrainable_dataset_refused_before_availability(tmp_path):
    with pytest.raises(DatasetNotTrainable):
        run_governed(_cfg("qlora", datasets=(("ds@1", _asset("a2", training=False)),)), ExperimentStore(tmp_path / "e"))


def test_injected_test_trainer_is_recorded(tmp_path):
    store = ExperimentStore(tmp_path / "e.jsonl")

    def fake(c):
        return {"loss": 0.5}, []

    res = run_governed(_cfg("instruction_tuning"), store, trainer=fake, hardware="injected-test")
    run = store.get(res.run_id)
    assert run.metrics["loss"] == 0.5 and run.hardware == "injected-test"
    assert "fake" in run.entrypoint


# ---------------- perception ----------------


def _img(h=32, w=48):
    return ImageInput(np.zeros((h, w), np.uint8), source="test")


class _Prov:
    name = "fake"
    model_id = "fake-1"

    def __init__(self, task, labels):
        self.task, self.labels = task, labels

    def supports(self, t):
        return t is self.task

    def run(self, req):
        return self.labels


@pytest.mark.parametrize("task", list(PerceptionTask))
def test_no_provider_means_typed_refusal(task):
    if task is PerceptionTask.TOXICITY:
        req = PerceptionRequest(task, text="hello")
    else:
        req = PerceptionRequest(
            task, frames=(_img(), _img()), fps=10, consent_obtained=True, consent_reference="consent#1"
        )
    with pytest.raises(PerceptionUnavailable):
        PerceptionRegistry().run(req)


def test_facial_expression_requires_consent_and_refuses_identity():
    reg = PerceptionRegistry()
    reg.register(_Prov(PerceptionTask.FACIAL_EXPRESSION, [Label("happy", 0.9, extra={"person_id": "x"})]))
    with pytest.raises(PerceptionContractError, match="consent"):
        reg.run(PerceptionRequest(PerceptionTask.FACIAL_EXPRESSION, frames=(_img(),)))
    ok = PerceptionRequest(
        PerceptionTask.FACIAL_EXPRESSION, frames=(_img(),), consent_obtained=True, consent_reference="c1"
    )
    with pytest.raises(PerceptionContractError, match="identity"):
        reg.run(ok)
    reg2 = PerceptionRegistry()
    reg2.register(_Prov(PerceptionTask.FACIAL_EXPRESSION, [Label("happy", 0.9)]))
    assert reg2.run(ok).labels[0].label == "happy"


def test_output_validation_boxes_confidence_text_and_time():
    def run(task, labels, **kw):
        reg = PerceptionRegistry()
        reg.register(_Prov(task, labels))
        return reg.run(PerceptionRequest(task, **kw))

    with pytest.raises(PerceptionContractError):
        run(PerceptionTask.OBJECT_DETECTION, [Label("cat", 0.5, box=(0, 0, 100, 10))], frames=(_img(),))
    with pytest.raises(PerceptionContractError):
        run(PerceptionTask.OBJECT_DETECTION, [Label("cat", 1.5, box=(0, 0, 10, 10))], frames=(_img(),))
    assert run(PerceptionTask.OBJECT_DETECTION, [Label("cat", 0.5, box=(0, 0, 10, 10))], frames=(_img(),)).labels
    with pytest.raises(PerceptionContractError):
        run(PerceptionTask.OCR, [Label("word", 0.5, box=(0, 0, 10, 10))], frames=(_img(),))
    with pytest.raises(PerceptionContractError):
        run(PerceptionTask.GESTURE, [Label("wave", 0.5, start_s=0, end_s=5)], frames=(_img(), _img()), fps=10)
    with pytest.raises(PerceptionContractError):
        run(PerceptionTask.TOXICITY, [Label("bad_label", 0.5)], text="x")
    assert run(PerceptionTask.TOXICITY, [Label("insult", 0.7)], text="x").labels[0].confidence == 0.7
    with pytest.raises(PerceptionContractError):
        PerceptionRegistry().run(PerceptionRequest(PerceptionTask.TOXICITY, text="  "))


def test_tracker_keeps_ids_through_motion_and_a_missed_frame():
    tr = IouKalmanTracker(iou_threshold=0.2, max_missed=2)
    a = lambda t: (10 + 3 * t, 10, 30 + 3 * t, 30)  # noqa: E731
    b = lambda t: (100 - 2 * t, 50, 120 - 2 * t, 70)  # noqa: E731
    ids = []
    for t in range(12):
        dets = [a(t), b(t)] if t != 6 else [b(t)]  # a is missed in frame 6
        ids.append({tid for tid, _ in tr.step(dets)})
    assert ids[0] == {1, 2} and ids[-1] == {1, 2} and ids[6] == {2}
    t1 = next(t for t in tr.tracks if t.track_id == 1)
    assert abs(t1.x[4] - 3) < 0.5  # learned velocity
    for _ in range(4):
        tr.step([])
    assert not tr.tracks and len(tr.finished) == 2
    assert iou((0, 0, 2, 2), (1, 1, 3, 3)) == pytest.approx(1 / 7)
