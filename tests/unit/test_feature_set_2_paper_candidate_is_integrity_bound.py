"""The only feature-set-2 model is explicitly paper-only and hash-bound."""

from __future__ import annotations

import hashlib
import json
import pytest

from ml.feature_set import FEATURE_SET_VERSION, assert_feature_set_compatible, model_feature_set_version
from ml.model_registry import ModelRegistry

pytestmark = pytest.mark.unit


def test_paper_candidate_is_loadable_feature_compatible_and_never_live() -> None:
    registry = ModelRegistry()
    paper = registry.paper_serving(mode="paper")
    assert paper is not None
    assert paper["version"] == "xgb_horizon5_fs2_clean_candidate"
    assert registry.paper_serving(mode="live") is None
    assert registry.active_version() is None, "paper candidate must not become the promoted model"

    entry = paper["entry"]
    artifact = registry._resolve_artifact(entry)
    assert artifact.is_file()
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert digest == entry["sha256"]

    sidecar_path = artifact.with_name(f"{artifact.stem}_meta.json")
    metadata = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert metadata["model_sha256"] == digest
    assert metadata["feature_set_version"] == FEATURE_SET_VERSION
    assert metadata["oos_accuracy"] < metadata["oos_majority_baseline_accuracy"]
    assert entry["sharpe_gate_passed"] is False

    model = registry.load_model(paper["version"])
    assert model_feature_set_version(model) == FEATURE_SET_VERSION
    assert_feature_set_compatible(model)
