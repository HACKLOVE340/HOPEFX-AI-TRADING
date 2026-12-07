"""Domains 46 and 49: run-plan contracts, parallel-degree validation, and the refusal to train."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from ai.knowledge.lifecycle import AssetState
from ai.knowledge.registry import Asset
from ai.knowledge.sources import LicenceReview, Source, SourceType
from ml.distributed import ClusterUnavailable, ComputePlan, PlanInvalid, launch
from ml.pretraining import (
    CheckpointSchedule,
    HardwareAssumption,
    MixtureRefused,
    PretrainingRunPlan,
    TokenBudget,
    build_mixture,
    execute,
)


def plan(**kw) -> ComputePlan:
    base = {
        "nodes": 4,
        "gpus_per_node": 8,
        "data_parallel": 4,
        "tensor_parallel": 4,
        "pipeline_parallel": 2,
        "micro_batch_size": 2,
        "global_batch_size": 64,
        "num_layers": 32,
        "num_attention_heads": 32,
    }
    return ComputePlan(**{**base, **kw})


def test_valid_layout():
    p = plan().validate()
    assert p.world_size == 32 and p.gradient_accumulation_steps() == 8


@pytest.mark.parametrize(
    "kw,fragment",
    [
        ({"data_parallel": 2}, "world size"),
        ({"tensor_parallel": 16, "data_parallel": 1, "pipeline_parallel": 2}, "tensor parallel must divide"),
        ({"num_layers": 33}, "num_layers"),
        ({"num_attention_heads": 30}, "num_attention_heads"),
        ({"global_batch_size": 60}, "global_batch_size"),
        ({"nodes": 0}, "nodes must be"),
    ],
)
def test_invalid_layouts(kw, fragment):
    with pytest.raises(PlanInvalid, match=fragment):
        plan(**kw).validate()


def test_all_problems_are_reported_together():
    assert len(plan(num_layers=33, num_attention_heads=30, data_parallel=2).problems()) >= 3


def test_launch_validates_then_refuses():
    with pytest.raises(PlanInvalid):
        launch(plan(data_parallel=2))
    with pytest.raises(ClusterUnavailable, match="No GPU cluster"):
        launch(plan())


def asset(i: str, *, train: bool = True, state: AssetState = AssetState.APPROVED, personal: bool = False) -> Asset:
    src = Source(
        id=f"s-{i}",
        provider="p",
        canonical_url="https://example.com",
        source_type=SourceType.DOCUMENTATION,
        owner="owner",
        retrieval_allowed=True,
        training_allowed=train,
        personal_data_present=personal,
        licence_review_status=LicenceReview.APPROVED,
    )
    now = datetime.now(UTC)
    return Asset(i, src, f"{int(i):064x}", None, None, now, state=state)


def test_mixture_normalises_and_is_deterministic():
    m = build_mixture([(asset("1"), 3.0), (asset("2"), 1.0)])
    assert [e.weight for e in m.entries] == [0.75, 0.25]
    assert m.manifest_sha256 == build_mixture([(asset("2"), 1.0), (asset("1"), 3.0)]).manifest_sha256


def test_mixture_refuses_uncleared_assets_naming_each():
    with pytest.raises(MixtureRefused) as e:
        build_mixture(
            [
                (asset("1"), 1),
                (asset("2", train=False), 1),
                (asset("3", state=AssetState.DISCOVERED), 1),
                (asset("4", personal=True), 1),
            ]
        )
    assert set(e.value.refusals) == {"2", "3", "4"}
    with pytest.raises(MixtureRefused):
        build_mixture([])


def run_plan() -> PretrainingRunPlan:
    return PretrainingRunPlan(
        "demo",
        build_mixture([(asset("1"), 1.0)]),
        TokenBudget(total_tokens=2_000_000_000, sequence_length=4096, parameters=1_000_000_000),
        plan(),
        CheckpointSchedule(every_steps=1000),
        HardwareAssumption(peak_flops_per_gpu=1e15, model_flops_utilisation=0.4, usd_per_gpu_hour=2.0),
    )


def test_cost_estimate_arithmetic_and_labelling():
    r = run_plan()
    c = r.estimate_cost()
    assert c.total_flops == 6e9 * 2e9 and c.is_estimate
    assert c.gpu_hours == pytest.approx(1.2e19 / 4e14 / 3600)
    assert c.wall_clock_hours == pytest.approx(c.gpu_hours / 32) and c.usd == pytest.approx(c.gpu_hours * 2)
    assert r.total_steps() == -(-2_000_000_000 // (64 * 4096))
    assert CheckpointSchedule(1000).steps(2500) == [1000, 2000]


def test_execute_refuses():
    with pytest.raises(ClusterUnavailable, match="No GPU cluster"):
        execute(run_plan())
