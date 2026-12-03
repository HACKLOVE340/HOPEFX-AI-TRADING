"""Quantised GGUF runtime repositories in the pinned manifest. No network."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from ai.gateway.manifest_tiers import manifest_to_tier_models
from scripts import build_model_manifest as b

MANIFEST = Path(__file__).resolve().parents[2] / "ml" / "model_manifest" / "manifest.json"
LIC = b"Apache License\nVersion 2.0\n"
QUANTS = ("Q4_K_M", "Q5_0", "Q5_K_M", "Q6_K", "Q8_0")


def _blob(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _api(licence="apache-2.0", gated=False):
    files = [
        {"rfilename": "LICENSE", "size": len(LIC), "blobId": _blob(LIC)},
        {"rfilename": "README.md", "size": 5, "blobId": "c" * 40},
        {"rfilename": "params", "size": 7, "blobId": "d" * 40},
    ]
    for i, q in enumerate(QUANTS):
        files.append(
            {
                "rfilename": f"m-{q}.gguf",
                "size": 1000 + i,
                "blobId": "e" * 40,
                "lfs": {"sha256": f"{i:x}" * 64, "size": 1000 + i},
            }
        )
    return {
        "id": "org/m-GGUF",
        "sha": "a" * 40,
        "gated": gated,
        "private": False,
        "cardData": {"license": licence},
        "siblings": files,
    }


def test_quantised_runtime_is_an_accepted_role_and_other_roles_still_refuse():
    rec = b.build_record("org/m-GGUF", "S", "quantised_runtime", _api(), licence_text=LIC)
    assert rec["role"] == "quantised_runtime" and rec["distillation_eligible"] is True
    assert rec["download_approved"] is False and rec["licence_file_read"] is True
    with pytest.raises(b.ManifestRefused, match="role"):
        b.build_record("org/m-GGUF", "S", "mystery", _api(), licence_text=LIC)


def test_every_quant_file_is_recorded_with_size_and_lfs_sha256():
    rec = b.build_record("org/m-GGUF", "S", "quantised_runtime", _api(), licence_text=LIC)
    ggufs = [f for f in rec["files"] if f["path"].endswith(".gguf")]
    assert [f["path"] for f in ggufs] == sorted(f"m-{q}.gguf" for q in QUANTS)
    assert all(len(f["sha256"]) == 64 and "git_blob_id" not in f and f["size"] >= 1000 for f in ggufs)


def test_gguf_repo_without_a_licence_file_is_not_distillation_eligible():
    api = _api()
    api["siblings"] = [s for s in api["siblings"] if s["rfilename"] != "LICENSE"]
    rec = b.build_record("org/m-GGUF", "S", "quantised_runtime", api)
    assert rec["distillation_eligible"] is False and rec["distillation_block_reason"] == "no_licence_file"


def test_gguf_repo_with_a_disallowed_or_gated_licence_is_refused():
    with pytest.raises(b.ManifestRefused):
        b.build_record("org/m-GGUF", "S", "quantised_runtime", _api(licence="other"), licence_text=LIC)
    with pytest.raises(b.ManifestRefused, match="gated"):
        b.build_record("org/m-GGUF", "S", "quantised_runtime", _api(gated="auto"), licence_text=LIC)


def test_default_specs_pin_the_two_gguf_repositories():
    specs = {r: (t, ro) for r, t, ro in b.DEFAULT_SPECS}
    assert specs["Qwen/Qwen3-4B-GGUF"] == ("S", "quantised_runtime")
    assert specs["Qwen/Qwen3-8B-GGUF"] == ("M", "quantised_runtime")
    assert len(specs) == 10


@pytest.mark.parametrize(
    ("repo", "tier", "q4"),
    [("Qwen/Qwen3-4B-GGUF", "S", "Qwen3-4B-Q4_K_M.gguf"), ("Qwen/Qwen3-8B-GGUF", "M", "Qwen3-8B-Q4_K_M.gguf")],
)
def test_committed_manifest_holds_the_gguf_record(repo, tier, q4):
    data = json.loads(MANIFEST.read_text())
    rec = next(r for r in data["models"] if r["id"] == repo)
    assert rec["tier"] == tier and rec["role"] == "quantised_runtime"
    assert rec["licence"] == "apache-2.0" and rec["gated"] is False
    assert rec["download_approved"] is False and rec["can_train"] is False and rec["can_retrieve"] is False
    assert rec["licence_file_read"] is True and rec["distillation_eligible"] is True
    assert len(rec["revision"]) == 40 and len(rec["licence_file_sha256"]) == 64
    by = {f["path"]: f for f in rec["files"]}
    for q in QUANTS:
        f = by[q4.replace("Q4_K_M", q)]
        assert len(f["sha256"]) == 64 and f["size"] > 10**9
    assert {"LICENSE", "README.md", "params"} <= set(by)
    assert rec["total_bytes"] == sum(f["size"] for f in rec["files"])


def test_gguf_records_map_to_cpu_tier_models_unrun():
    data = json.loads(MANIFEST.read_text())
    by = {m.id: m for m in manifest_to_tier_models(data)}
    for repo in ("Qwen/Qwen3-4B-GGUF", "Qwen/Qwen3-8B-GGUF"):
        assert by[repo].hardware_need.kind == "cpu" and not by[repo].measured
