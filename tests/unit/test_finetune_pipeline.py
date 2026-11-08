"""Domain 47: governed LoRA fine-tuning contract. torch/peft are NOT installed here."""

from __future__ import annotations

import ast
import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from ai.knowledge import Asset, AssetState, LicenceReview, Source, SourceType
from ml.experiment_tracker import ExperimentStore, Threshold
from ml.finetune import (
    DatasetNotTrainable,
    FineTuneConfig,
    FineTuneConfigError,
    LoraHyperparameters,
    TrainerUnavailable,
    TrainingDataset,
    missing_trainer_packages,
    promotion_check,
    run_finetune,
)
from ml.finetune import pipeline as pl

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _asset(aid: str, *, training: bool = True, state: AssetState = AssetState.APPROVED) -> Asset:
    src = Source(
        id=f"src-{aid}",
        provider="p",
        canonical_url="https://example.invalid",
        source_type=list(SourceType)[0],
        owner="owner",
        retrieval_allowed=True,
        training_allowed=training,
        licence_review_status=LicenceReview.APPROVED,
    )
    return Asset(aid, src, hashlib.sha256(aid.encode()).hexdigest(), None, None, T0, state=state)


def _cfg(tmp_path: Path, **kw) -> FineTuneConfig:
    base = dict(
        base_model_id="toy/base",
        datasets=(TrainingDataset("ds-1@v1", _asset("a1")),),
        author="alice",
        git_commit="abcdef1",
        output_dir=str(tmp_path / "out"),
        seed=7,
    )
    base.update(kw)
    return FineTuneConfig(**base)


@pytest.mark.parametrize(
    "lora",
    [
        LoraHyperparameters(r=0),
        LoraHyperparameters(alpha=-1),
        LoraHyperparameters(dropout=1.0),
        LoraHyperparameters(target_modules=()),
        LoraHyperparameters(learning_rate=0),
        LoraHyperparameters(epochs=0),
    ],
)
def test_invalid_lora_config_refused(tmp_path, lora):
    with pytest.raises(FineTuneConfigError):
        _cfg(tmp_path, lora=lora).validate()


def test_invalid_run_config_refused(tmp_path):
    for kw in (
        {"base_model_id": " "},
        {"datasets": ()},
        {"seed": -1},
        {"datasets": (TrainingDataset("d", _asset("a1")), TrainingDataset("d", _asset("a2")))},
    ):
        with pytest.raises(FineTuneConfigError):
            _cfg(tmp_path, **kw).validate()


def test_dataset_without_training_permission_is_refused_and_nothing_recorded(tmp_path):
    store = ExperimentStore(tmp_path / "runs.jsonl")
    for asset in (_asset("a2", training=False), _asset("a3", state=AssetState.DISCOVERED)):
        cfg = _cfg(tmp_path, datasets=(TrainingDataset("ds", asset),))
        with pytest.raises(DatasetNotTrainable):
            run_finetune(cfg, store, trainer=lambda c: ({"loss": 1.0}, []))
    assert store.runs() == []


def test_trainer_unavailable_refuses_without_faking(tmp_path, monkeypatch):
    store = ExperimentStore(tmp_path / "runs.jsonl")
    monkeypatch.setattr(pl, "missing_trainer_packages", lambda: ["peft"])
    with pytest.raises(TrainerUnavailable, match="No training was performed"):
        run_finetune(_cfg(tmp_path), store)
    assert store.runs() == []


def test_this_environment_really_lacks_the_trainer():
    # Recorded fact for the domain register: training cannot run here.
    assert missing_trainer_packages(), "torch/transformers/peft now installed: add a CPU smoke run"


def test_run_is_recorded_and_promotion_only_via_promotion_eligible(tmp_path):
    store = ExperimentStore(tmp_path / "runs.jsonl")
    art = tmp_path / "adapter.bin"

    def stub_trainer(cfg):
        art.write_bytes(b"adapter")
        return {"eval_loss": 0.5}, [str(art)]

    base = run_finetune(_cfg(tmp_path), store, trainer=lambda c: ({"eval_loss": 0.6}, []))
    res = run_finetune(_cfg(tmp_path, parent_baseline_run_id=base.run_id), store, trainer=stub_trainer)
    run = store.get(res.run_id)
    assert run.finished and run.seed == 7
    assert run.datasets[0].sha256 == _asset("a1").sha256
    assert run.hyperparameters["r"] == 8 and run.hyperparameters["base_model_id"] == "toy/base"
    assert "trainer=" in run.entrypoint  # injected trainer is visible in the record
    th = {"eval_loss": Threshold(higher_is_better=False)}
    elig = promotion_check(res.run_id, store, th)
    assert not elig.eligible and any("approver" in r for r in elig.reasons)
    store.approve(res.run_id, "bob")
    assert promotion_check(res.run_id, store, th).eligible


def test_never_registers_or_activates_a_model():
    for p in Path("ml/finetune").glob("*.py"):
        tree = ast.parse(p.read_text())
        mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not any("model_registry" in m or m.startswith(("execution", "brokers", "risk")) for m in mods), p
