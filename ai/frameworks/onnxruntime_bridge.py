# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""ONNX Runtime: a CPU inference session over a manifest-verified model.

`load_session` refuses a model file that a signed `ai.supply_chain` manifest
does not vouch for (unless `require_manifest=False` is passed explicitly), then
opens an `InferenceSession` on the CPU provider. `run` returns NumPy outputs
keyed by output name. Not wired to trading.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from ai.frameworks._core import FrameworkError, get_adapter, verified_artifact


def load_session(
    model_path: str | Path,
    *,
    manifest: Any = None,
    base_dir: str | Path | None = None,
    key: str | bytes | None = None,
    require_manifest: bool = True,
    providers: tuple[str, ...] = ("CPUExecutionProvider",),
) -> Any:
    path = verified_artifact(
        model_path, manifest=manifest, base_dir=base_dir, key=key, require_manifest=require_manifest
    )
    ort = get_adapter("onnxruntime").require()
    return ort.InferenceSession(str(path), providers=list(providers))


def run(session: Any, inputs: dict[str, Any]) -> dict[str, np.ndarray]:
    expected = {i.name for i in session.get_inputs()}
    if set(inputs) != expected:
        raise FrameworkError(f"inputs {sorted(inputs)} do not match model inputs {sorted(expected)}")
    names = [o.name for o in session.get_outputs()]
    outputs = session.run(names, {k: np.asarray(v) for k, v in inputs.items()})
    return {n: np.asarray(o) for n, o in zip(names, outputs, strict=True)}
