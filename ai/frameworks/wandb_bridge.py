# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Weights & Biases: an offline mirror of `ml/experiment_tracker.py` runs.

The hash-chained experiment store stays the record; W&B is a view of it.
`mirror_run` logs one finished `TrainingRun` (hyperparameters, datasets,
metrics, artifact hashes) in `mode="offline"` by default, which writes to a
local directory and sends nothing. Online mode needs `allow_online=True`.
Nothing here promotes or activates a model.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from ai.frameworks._core import FrameworkError, FrameworkGovernanceError, get_adapter

_MODES = {"offline", "disabled", "online"}


def mirror_run(
    run: Any,
    *,
    project: str = "hopefx",
    mode: str = "offline",
    allow_online: bool = False,
    directory: str | None = None,
) -> str:
    if mode not in _MODES:
        raise FrameworkError(f"mode must be one of {sorted(_MODES)}")
    if mode == "online" and not allow_online:
        raise FrameworkGovernanceError("online W&B logging sends data off-host; pass allow_online=True deliberately")
    if not getattr(run, "finished", False):
        raise FrameworkError(f"run {getattr(run, 'run_id', '?')!r} is not finished; mirror finished runs only")
    wandb = get_adapter("wandb").require()
    config = {
        "hyperparameters": dict(run.hyperparameters),
        "seed": run.seed,
        "git_commit": run.git_commit,
        "entrypoint": run.entrypoint,
        "feature_set_id": run.feature_set_id,
        "datasets": [asdict(d) for d in run.datasets],
        "parent_baseline_run_id": run.parent_baseline_run_id,
        "source": "ml/experiment_tracker.py",
    }
    wb = wandb.init(project=project, name=run.run_id, id=run.run_id, mode=mode, config=config, dir=directory)
    try:
        wb.log(dict(run.metrics))
        wb.summary["artifacts_sha256"] = dict(run.artifacts)
    finally:
        wb.finish()
    return str(run.run_id)
