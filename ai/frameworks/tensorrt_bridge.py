# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""NVIDIA TensorRT: deserialise a manifest-verified engine.

Only verifies and deserialises; executing needs a CUDA context and buffers this
repository has no host for. Refuses an engine that does not verify, and refuses
when deserialisation returns nothing rather than pretending an engine loaded.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ai.frameworks._core import FrameworkError, get_adapter, verified_artifact


def load_engine(
    engine_path: str | Path,
    *,
    manifest: Any = None,
    base_dir: str | Path | None = None,
    key: str | bytes | None = None,
    require_manifest: bool = True,
) -> Any:
    path = verified_artifact(
        engine_path, manifest=manifest, base_dir=base_dir, key=key, require_manifest=require_manifest
    )
    trt = get_adapter("tensorrt").require()
    runtime = trt.Runtime(trt.Logger(trt.Logger.WARNING))
    engine = runtime.deserialize_cuda_engine(path.read_bytes())
    if engine is None:
        raise FrameworkError(f"TensorRT could not deserialise {path}")
    return engine
