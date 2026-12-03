"""Map pinned-manifest records to ``TierModel`` objects (pure; nothing is loaded).

Input is the parsed ``ml/model_manifest/manifest.json``. Output models are in
state ``registered`` with ``measured`` empty, so the router never picks them
until a human-approved ``servable`` transition and a recorded eval exist. Nothing
here downloads, loads or imports into the chat or trading path.

Hardware need is derived from the tier:

* S and M: CPU.
* L and XL: GPU with ``min_vram_gb = ceil(W * OVERHEAD)`` where ``W`` is the sum
  of the repository's ``*.safetensors`` file sizes in GB (1e9 bytes) - the bf16
  checkpoint - and ``OVERHEAD = 1.2`` covers KV cache and activations. Gating on
  the bf16 figure means a host is never reported eligible for a model that would
  not fit at full precision. The 4-bit lower bound, ``ceil(W / 4 * OVERHEAD)``
  (``min_vram_4bit_gb``), is the floor below which no quantisation helps; it is
  exposed for planning but is not what ``TierModel.hardware_need`` uses.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from ai.gateway.tiers import CPU, ModelTier, TierModel, gpu

OVERHEAD = 1.2
_GB = 1e9


def _weight_gb(rec: Mapping[str, Any]) -> float:
    total = sum(f["size"] for f in rec.get("files", ()) if str(f.get("path", "")).endswith(".safetensors"))
    return total / _GB


def min_vram_bf16_gb(rec: Mapping[str, Any]) -> int:
    return math.ceil(_weight_gb(rec) * OVERHEAD)


def min_vram_4bit_gb(rec: Mapping[str, Any]) -> int:
    return math.ceil(_weight_gb(rec) / 4 * OVERHEAD)


def _tier(name: Any) -> ModelTier:
    try:
        return ModelTier[str(name)]
    except KeyError:
        raise ValueError(f"unknown tier {name!r}") from None


def manifest_to_tier_models(manifest: Mapping[str, Any]) -> list[TierModel]:
    records = manifest.get("models") if isinstance(manifest, Mapping) else None
    if not records:
        raise ValueError("manifest has no models")
    out: list[TierModel] = []
    for rec in records:
        tier = _tier(rec.get("tier"))
        if tier >= ModelTier.L:
            if _weight_gb(rec) <= 0:
                raise ValueError(f"{rec.get('id')}: no .safetensors weight files to size the GPU need from")
            need = gpu(min_vram_bf16_gb(rec))
        else:
            need = CPU
        out.append(
            TierModel(
                id=str(rec["id"]),
                tier=tier,
                # The manifest carries no ordering version; within a tier the
                # router's choice is decided by measured evals, not by this.
                version=(0,),
                base_model=str(rec["id"]),
                licence=str(rec["licence"]),
                sha256=None,  # a repository has no single weights hash; files carry their own
                hardware_need=need,
            )
        )
    return out
