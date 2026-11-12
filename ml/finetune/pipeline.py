# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""PEFT/LoRA run config, dataset permission gate, trainer availability and tracker recording."""

from __future__ import annotations

import importlib.util
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ml.training_clearance import GovernedAsset as Asset
from ml.training_clearance import can_train
from ml.experiment_tracker import DatasetRef, Eligibility, ExperimentStore, Threshold, promotion_eligible

#: All three must be importable for the real trainer to run.
REQUIRED_PACKAGES: tuple[str, ...] = ("torch", "transformers", "peft")
ENTRYPOINT = "ml.finetune.pipeline:run_finetune"


class FineTuneConfigError(ValueError):
    """The run config is invalid."""


class DatasetNotTrainable(PermissionError):
    """A dataset's knowledge asset does not permit training (``can_train`` is False)."""


class TrainerUnavailable(RuntimeError):
    """torch/transformers/peft are not installed here. No training happened; nothing was faked."""


@dataclass(frozen=True)
class LoraHyperparameters:
    r: int = 8
    alpha: int = 16
    dropout: float = 0.05
    target_modules: tuple[str, ...] = ("q_proj", "v_proj")
    learning_rate: float = 2e-4
    epochs: int = 1
    batch_size: int = 4
    max_seq_len: int = 512

    def validate(self) -> None:
        if isinstance(self.r, bool) or not isinstance(self.r, int) or self.r <= 0:
            raise FineTuneConfigError("r must be a positive int")
        if isinstance(self.alpha, bool) or not isinstance(self.alpha, int) or self.alpha <= 0:
            raise FineTuneConfigError("alpha must be a positive int")
        if not 0.0 <= self.dropout < 1.0:
            raise FineTuneConfigError("dropout must be in [0, 1)")
        if not self.target_modules or any(not str(m).strip() for m in self.target_modules):
            raise FineTuneConfigError("target_modules must be non-empty names")
        if not (self.learning_rate > 0 and self.learning_rate < 1):
            raise FineTuneConfigError("learning_rate must be in (0, 1)")
        for name in ("epochs", "batch_size", "max_seq_len"):
            v = getattr(self, name)
            if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
                raise FineTuneConfigError(f"{name} must be a positive int")


@dataclass(frozen=True)
class TrainingDataset:
    """A dataset version, bound to its governed knowledge asset. sha256 comes from the asset."""

    dataset_id: str
    asset: Asset

    @property
    def sha256(self) -> str:
        return self.asset.sha256


@dataclass(frozen=True)
class FineTuneConfig:
    base_model_id: str
    datasets: tuple[TrainingDataset, ...]
    author: str
    git_commit: str
    output_dir: str
    lora: LoraHyperparameters = field(default_factory=LoraHyperparameters)
    seed: int = 0
    parent_baseline_run_id: str | None = None

    def validate(self) -> None:
        if not self.base_model_id.strip():
            raise FineTuneConfigError("base_model_id is required")
        if not self.datasets:
            raise FineTuneConfigError("at least one dataset version is required")
        ids = [d.dataset_id for d in self.datasets]
        if any(not i.strip() for i in ids) or len(set(ids)) != len(ids):
            raise FineTuneConfigError("dataset ids must be non-empty and unique")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int) or self.seed < 0:
            raise FineTuneConfigError("seed must be a non-negative int")
        if not self.author.strip() or not self.output_dir.strip():
            raise FineTuneConfigError("author and output_dir are required")
        self.lora.validate()

    def hyperparameters(self) -> dict[str, Any]:
        hp = asdict(self.lora)
        hp["target_modules"] = list(self.lora.target_modules)
        hp["base_model_id"] = self.base_model_id
        return hp


@dataclass(frozen=True)
class FineTuneResult:
    run_id: str
    metrics: Mapping[str, float]
    artifacts: tuple[str, ...]


#: A trainer receives the validated config and returns (metrics, artifact paths written).
Trainer = Callable[[FineTuneConfig], tuple[Mapping[str, float], Sequence[str]]]


def missing_trainer_packages() -> list[str]:
    return [p for p in REQUIRED_PACKAGES if importlib.util.find_spec(p) is None]


def check_datasets_trainable(datasets: Sequence[TrainingDataset]) -> None:
    refused = [d.dataset_id for d in datasets if not can_train(d.asset)]
    if refused:
        raise DatasetNotTrainable(f"dataset(s) not permitted for training (can_train is False): {', '.join(refused)}")


def peft_trainer(config: FineTuneConfig) -> tuple[Mapping[str, float], Sequence[str]]:  # pragma: no cover - needs peft
    """Real LoRA training with transformers + peft. Only reachable when all three packages import.

    Training texts are read as JSONL ``{"text": ...}`` from ``<output_dir>/train.jsonl``,
    which the caller materialises from the permitted assets beforehand. Never
    executed in this repository's environment (peft is not installed). Only
    adapter weights are saved; nothing is registered.
    """
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.manual_seed(config.seed)
    out = Path(config.output_dir)
    texts = [json.loads(line)["text"] for line in (out / "train.jsonl").read_text().splitlines() if line.strip()]
    tok = AutoTokenizer.from_pretrained(config.base_model_id)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    model = AutoModelForCausalLM.from_pretrained(config.base_model_id)
    lc = config.lora
    model = get_peft_model(
        model,
        LoraConfig(
            r=lc.r,
            lora_alpha=lc.alpha,
            lora_dropout=lc.dropout,
            target_modules=list(lc.target_modules),
            task_type="CAUSAL_LM",
        ),
    )
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=lc.learning_rate)
    model.train()
    last = float("nan")
    for _ in range(lc.epochs):
        for i in range(0, len(texts), lc.batch_size):
            batch = tok(
                texts[i : i + lc.batch_size],
                return_tensors="pt",
                padding=True,
                truncation=True,
                max_length=lc.max_seq_len,
            )
            loss = model(**batch, labels=batch["input_ids"]).loss
            loss.backward()
            opt.step()
            opt.zero_grad()
            last = float(loss.item())
    adapter_dir = out / "adapter"
    model.save_pretrained(str(adapter_dir))
    artifacts = sorted(str(p) for p in adapter_dir.rglob("*") if p.is_file())
    return {"train_loss": last}, artifacts


def run_finetune(
    config: FineTuneConfig,
    store: ExperimentStore,
    *,
    trainer: Trainer | None = None,
    hardware: str = "cpu",
) -> FineTuneResult:
    """Validate -> permission gate -> trainer availability -> record start -> train -> record finish.

    Order matters: an invalid, unpermitted or untrainable run is refused BEFORE
    anything is recorded, because no training happened. ``trainer`` defaults to
    the real peft trainer; injecting one is a test seam and the tracker records
    which entrypoint ran. Nothing is registered or activated.
    """
    config.validate()
    check_datasets_trainable(config.datasets)
    if trainer is None:
        missing = missing_trainer_packages()
        if missing:
            raise TrainerUnavailable(
                f"LoRA training cannot run here: missing {', '.join(missing)}. No training was performed or simulated."
            )
        trainer = peft_trainer
    entrypoint = (
        ENTRYPOINT if trainer is peft_trainer else f"{ENTRYPOINT}[trainer={getattr(trainer, '__qualname__', 'custom')}]"
    )
    run_id = store.start_run(
        author=config.author,
        git_commit=config.git_commit,
        entrypoint=entrypoint,
        datasets=[DatasetRef(d.dataset_id, d.sha256) for d in config.datasets],
        feature_set_id=f"lora:{config.base_model_id}",
        hyperparameters=config.hyperparameters(),
        seed=config.seed,
        hardware=hardware,
        parent_baseline_run_id=config.parent_baseline_run_id,
    )
    metrics, artifacts = trainer(config)
    run = store.finish_run(run_id, metrics=metrics, artifact_paths=list(artifacts))
    return FineTuneResult(run.run_id, dict(run.metrics), tuple(run.artifacts))


def promotion_check(run_id: str, store: ExperimentStore, thresholds: Mapping[str, Threshold]) -> Eligibility:
    """Yes/no only, via ``promotion_eligible``. Registers and activates nothing."""
    return promotion_eligible(store.get(run_id), store, thresholds)
