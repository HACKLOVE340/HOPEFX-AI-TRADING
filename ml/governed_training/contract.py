# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""One governed run path for GPU/pretrained-model training capabilities.

Order: validate config -> capability-specific validation -> dataset
permission (``can_train``) -> trainer availability (packages, CUDA) ->
record start -> train -> record finish. Anything refused before "record
start" leaves no run in the ledger, because no training happened.
"""

from __future__ import annotations

import importlib.util
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ml.training_clearance import GovernedAsset as Asset
from ml.training_clearance import can_train
from ml.experiment_tracker import DatasetRef, ExperimentStore


class RunConfigError(ValueError):
    pass


class DatasetNotTrainable(PermissionError):
    pass


class TrainerUnavailable(RuntimeError):
    """Required packages or hardware are absent. No training was performed or simulated."""


def _pos_int(params: Mapping[str, Any], name: str) -> int:
    v = params.get(name)
    if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
        raise RunConfigError(f"{name} must be a positive int")
    return v


def _in(params: Mapping[str, Any], name: str, allowed: tuple) -> Any:
    v = params.get(name)
    if v not in allowed:
        raise RunConfigError(f"{name} must be one of {allowed}")
    return v


def _frac(params: Mapping[str, Any], name: str, lo: float = 0.0, hi: float = 1.0) -> float:
    v = params.get(name)
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= float(v) <= hi:
        raise RunConfigError(f"{name} must be a number in [{lo}, {hi}]")
    return float(v)


def _v_pretraining(p):
    _pos_int(p, "token_budget")
    _pos_int(p, "context_length")
    _pos_int(p, "n_params")


def _v_instruction(p):
    _in(p, "format", ("chat", "instruction_response"))
    _pos_int(p, "max_seq_len")
    if not p.get("eval_split_id"):
        raise RunConfigError("instruction tuning needs a held-out eval_split_id")


def _v_qlora(p):
    if p.get("bits") != 4:
        raise RunConfigError("QLoRA is 4-bit: bits must be 4")
    _in(p, "quant_type", ("nf4", "fp4"))
    _pos_int(p, "r")
    if not isinstance(p.get("double_quant"), bool):
        raise RunConfigError("double_quant must be a bool")


def _v_rft(p):
    if not p.get("grader_id"):
        raise RunConfigError("reinforcement fine-tuning needs a named grader_id")
    _frac(p, "kl_coef", 0.0, 10.0)
    _in(p, "algorithm", ("ppo", "grpo", "rloo"))
    if p.get("grader_is_policy"):
        raise RunConfigError("the grader may not be the policy being trained")


def _v_image(p):
    _pos_int(p, "resolution")
    _in(p, "kind", ("diffusion", "autoregressive"))
    if not p.get("watermark"):
        raise RunConfigError("generated images must be watermarked: watermark must be True")


def _v_video(p):
    _pos_int(p, "resolution")
    _pos_int(p, "frames")
    _frac(p, "fps", 1, 120)
    if not p.get("watermark"):
        raise RunConfigError("generated video must be watermarked: watermark must be True")


def _v_video_model(p):
    _pos_int(p, "frames")
    _in(p, "task", ("classification", "captioning", "temporal_localisation"))


@dataclass(frozen=True)
class Capability:
    key: str
    crosswalk: str
    packages: tuple[str, ...]
    needs_cuda: bool
    validate: Callable[[Mapping[str, Any]], None]


CAPABILITIES: dict[str, Capability] = {
    c.key: c
    for c in (
        Capability("pretraining", "3.7.01", ("torch", "transformers"), True, _v_pretraining),
        Capability("instruction_tuning", "3.7.03", ("torch", "transformers", "trl"), False, _v_instruction),
        Capability("qlora", "3.7.06", ("torch", "transformers", "peft", "bitsandbytes"), True, _v_qlora),
        Capability("reinforcement_finetuning", "3.7.07", ("torch", "transformers", "trl"), True, _v_rft),
        Capability("image_generation", "3.8.03", ("torch", "diffusers"), True, _v_image),
        Capability("video_generation", "3.8.04", ("torch", "diffusers"), True, _v_video),
        Capability("video_model", "3.1.20", ("torch", "transformers"), True, _v_video_model),
    )
}


@dataclass(frozen=True)
class GovernedRunConfig:
    capability: str
    base_model_id: str
    datasets: tuple[tuple[str, Asset], ...]  # (dataset_id, governed asset)
    author: str
    git_commit: str
    params: Mapping[str, Any] = field(default_factory=dict)
    seed: int = 0

    def validate(self) -> Capability:
        cap = CAPABILITIES.get(self.capability)
        if cap is None:
            raise RunConfigError(f"unknown capability {self.capability!r}")
        if self.capability != "pretraining" and not self.base_model_id.strip():
            raise RunConfigError("base_model_id is required")
        if not self.datasets:
            raise RunConfigError("at least one dataset is required")
        ids = [d for d, _ in self.datasets]
        if any(not i.strip() for i in ids) or len(set(ids)) != len(ids):
            raise RunConfigError("dataset ids must be non-empty and unique")
        if not self.author.strip() or not self.git_commit.strip():
            raise RunConfigError("author and git_commit are required")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int) or self.seed < 0:
            raise RunConfigError("seed must be a non-negative int")
        cap.validate(self.params)
        return cap


@dataclass(frozen=True)
class RunResult:
    run_id: str
    metrics: Mapping[str, float]
    artifacts: tuple[str, ...]


Trainer = Callable[[GovernedRunConfig], tuple[Mapping[str, float], Sequence[str]]]


def _cuda_available() -> bool:
    if importlib.util.find_spec("torch") is None:
        return False
    import torch  # pragma: no cover - torch absent here

    return bool(torch.cuda.is_available())  # pragma: no cover


def availability(cap: Capability) -> list[str]:
    """Reasons the real trainer cannot run here; empty means it can."""
    reasons = [f"missing package {p}" for p in cap.packages if importlib.util.find_spec(p) is None]
    if cap.needs_cuda and not _cuda_available():
        reasons.append("no CUDA device")
    return reasons


def run_governed(
    config: GovernedRunConfig,
    store: ExperimentStore,
    *,
    trainer: Trainer | None = None,
    hardware: str = "cpu",
) -> RunResult:
    """``trainer`` is required: no real trainer ships, because none can run here.

    Even with an injected trainer, the availability check still applies unless
    the caller passes ``hardware="injected-test"`` -- a test seam the ledger
    records verbatim in the run's ``hardware`` and ``entrypoint`` fields.
    """
    cap = config.validate()
    refused = [d for d, a in config.datasets if not can_train(a)]
    if refused:
        raise DatasetNotTrainable(f"not permitted for training (can_train is False): {', '.join(refused)}")
    reasons = availability(cap)
    if trainer is None or (reasons and hardware != "injected-test"):
        why = ", ".join(reasons) or "no trainer supplied"
        raise TrainerUnavailable(f"{cap.key} ({cap.crosswalk}) cannot run here: {why}. Nothing was trained.")
    run_id = store.start_run(
        author=config.author,
        git_commit=config.git_commit,
        entrypoint=f"ml.governed_training:{cap.key}[trainer={getattr(trainer, '__qualname__', 'custom')}]",
        datasets=[DatasetRef(d, a.sha256) for d, a in config.datasets],
        feature_set_id=f"{cap.key}:{config.base_model_id or 'from-scratch'}",
        hyperparameters={"capability": cap.key, **dict(config.params)},
        seed=config.seed,
        hardware=hardware,
        parent_baseline_run_id=None,
    )
    metrics, artifacts = trainer(config)
    run = store.finish_run(run_id, metrics=metrics, artifact_paths=list(artifacts))
    return RunResult(run.run_id, dict(run.metrics), tuple(run.artifacts))
