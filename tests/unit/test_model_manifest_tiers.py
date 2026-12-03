"""manifest -> TierModel mapping. Pure; nothing is loaded, downloaded or wired."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from ai.gateway.hardware import GpuInfo, HostReport
from ai.gateway.manifest_tiers import (
    OVERHEAD,
    manifest_to_tier_models,
    min_vram_4bit_gb,
    min_vram_bf16_gb,
)
from ai.gateway.tier_router import TaskBar, choose_tier
from ai.gateway.tiers import ModelState, ModelTier, TierRegistry

CPU_HOST = HostReport(cpu_cores=8, ram_gb=32.0, gpus=())
GPU_80 = HostReport(cpu_cores=32, ram_gb=256.0, gpus=(GpuInfo("fake", 80.0),))
GPU_24 = HostReport(cpu_cores=16, ram_gb=64.0, gpus=(GpuInfo("fake", 24.0),))
REAL = Path(__file__).resolve().parents[2] / "ml" / "model_manifest" / "manifest.json"


def _rec(mid="o/m", tier="S", weight=10 * 10**9, other=1000, licence="apache-2.0"):
    return {
        "id": mid,
        "tier": tier,
        "role": "primary",
        "revision": "a" * 40,
        "licence": licence,
        "gated": False,
        "can_train": False,
        "can_retrieve": False,
        "distillation_eligible": True,
        "total_bytes": weight + other,
        "files": [
            {"path": "a.safetensors", "size": weight, "sha256": "b" * 64},
            {"path": "config.json", "size": other, "git_blob_id": "c" * 40},
        ],
    }


def _mf(*recs):
    return {"schema_version": 1, "models": list(recs)}


def test_maps_to_registered_unmeasured_models():
    (m,) = manifest_to_tier_models(_mf(_rec()))
    assert m.id == "o/m" and m.tier is ModelTier.S and m.state is ModelState.REGISTERED
    assert dict(m.measured) == {} and m.licence == "apache-2.0" and m.base_model == "o/m"
    assert m.hardware_need.kind == "cpu"
    TierRegistry().register(m)  # accepted by the existing registry unchanged


def test_s_and_m_are_cpu_l_and_xl_are_gpu():
    ms = {
        m.id: m
        for m in manifest_to_tier_models(
            _mf(_rec("a/s", "S"), _rec("a/m", "M"), _rec("a/l", "L", 65 * 10**9), _rec("a/x", "XL", 470 * 10**9))
        )
    }
    assert ms["a/s"].hardware_need.kind == "cpu" and ms["a/m"].hardware_need.kind == "cpu"
    assert ms["a/l"].hardware_need.kind == "gpu" and ms["a/x"].hardware_need.kind == "gpu"
    assert ms["a/x"].hardware_need.min_vram_gb > ms["a/l"].hardware_need.min_vram_gb > 0


def test_vram_formula_documented_values():
    rec = _rec("a/l", "L", weight=65_540_000_000, other=10**6)
    assert min_vram_bf16_gb(rec) == math.ceil(65.54 * OVERHEAD)
    assert min_vram_4bit_gb(rec) == math.ceil(65.54 / 4 * OVERHEAD)
    assert min_vram_4bit_gb(rec) < min_vram_bf16_gb(rec)
    (m,) = manifest_to_tier_models(_mf(rec))
    assert m.hardware_need.min_vram_gb == min_vram_bf16_gb(rec)


def test_only_weight_files_count_towards_vram():
    rec = _rec("a/l", "L", weight=40 * 10**9, other=50 * 10**9)  # big non-weight junk
    assert min_vram_bf16_gb(rec) == math.ceil(40 * OVERHEAD)


def test_refuses_unknown_tier():
    with pytest.raises(ValueError, match="tier"):
        manifest_to_tier_models(_mf(_rec(tier="XXL")))


def test_refuses_gpu_tier_without_weight_files():
    rec = _rec("a/l", "L")
    rec["files"] = [rec["files"][1]]
    with pytest.raises(ValueError, match="weight"):
        manifest_to_tier_models(_mf(rec))


def test_refuses_empty_or_malformed_manifest():
    with pytest.raises(ValueError):
        manifest_to_tier_models({"models": []})
    with pytest.raises(ValueError):
        manifest_to_tier_models({})


def test_xl_and_l_not_eligible_on_cpu_only_host_via_router():
    reg = TierRegistry()
    for m in manifest_to_tier_models(_mf(_rec("a/l", "L", 65 * 10**9), _rec("a/x", "XL", 470 * 10**9))):
        reg.register(m)
        reg.transition(m.id, ModelState.SERVABLE, proposer="a", approver="b", reason="test")
        reg.record_eval(m.id, {"qa": 0.99}, source="unit-test")
    res = choose_tier(TaskBar("qa", 0.5), reg, CPU_HOST)
    assert res.chosen is None
    skipped = dict(res.skipped)
    assert "hardware" in skipped["a/l"] and "hardware" in skipped["a/x"]
    # and a 24 GB GPU is not enough for the 65 GB L model, 80 GB host is
    assert choose_tier(TaskBar("qa", 0.5), reg, GPU_24).chosen is None
    assert choose_tier(TaskBar("qa", 0.5), reg, GPU_80).chosen.id == "a/l"


def test_registered_unmeasured_models_are_never_routed_even_on_gpu():
    reg = TierRegistry()
    for m in manifest_to_tier_models(_mf(_rec("a/l", "L", 10**9))):
        reg.register(m)
    assert choose_tier(TaskBar("qa", 0.1), reg, GPU_80).chosen is None


def test_real_manifest_maps_and_registers_all_eight_unrun():
    data = json.loads(REAL.read_text())
    models = manifest_to_tier_models(data)
    assert len(models) == 8
    reg = TierRegistry()
    for m in models:
        reg.register(m)
        assert m.state is ModelState.REGISTERED and not m.measured
    by = {m.id: m for m in models}
    assert by["Qwen/Qwen3-235B-A22B"].tier is ModelTier.XL
    assert by["Qwen/Qwen3-4B"].hardware_need.kind == "cpu"
    assert choose_tier(TaskBar("qa", 0.0), reg, CPU_HOST).chosen is None


def test_module_imports_nothing_from_live_paths():
    src = (Path(__file__).resolve().parents[2] / "ai" / "gateway" / "manifest_tiers.py").read_text()
    for banned in ("chain", "risk", "kill_switch", "app_state", "requests", "urllib", "torch"):
        assert f"import {banned}" not in src and f"from {banned}" not in src


def test_committed_manifest_maps_to_tier_models_and_ignores_datasets():
    import json
    from pathlib import Path

    data = json.loads((Path(__file__).resolve().parents[2] / "ml" / "model_manifest" / "manifest.json").read_text())
    assert data["datasets"], "datasets section present"
    models = manifest_to_tier_models(data)
    assert len(models) == len(data["models"]) == 8
