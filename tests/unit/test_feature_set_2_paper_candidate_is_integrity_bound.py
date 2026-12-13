"""The feature-set-2 candidate stays registered and hash-bound, and is not served.

It was wired as the paper-only fallback on 2026-12-12. On 2026-12-13 the owner
decided to go back to the previous paper model (`xgb_horizon5_v3`), so the
candidate is kept on disk and in the registry as `staging`, but nothing serves
or promotes it.
"""

from __future__ import annotations

import hashlib
import json

import pytest

from ml.feature_set import FEATURE_SET_VERSION, assert_feature_set_compatible, model_feature_set_version
from ml.model_registry import ModelRegistry

pytestmark = pytest.mark.unit

CANDIDATE = "xgb_horizon5_fs2_clean_candidate"


def test_the_candidate_is_registered_hash_bound_and_feature_compatible() -> None:
    registry = ModelRegistry()
    entry = registry.get_version(CANDIDATE)
    assert entry is not None, "the candidate must stay registered"
    assert entry["state"] == "staging"
    assert entry["sharpe_gate_passed"] is False

    artifact = registry._resolve_artifact(entry)
    assert artifact.is_file()
    digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert digest == entry["sha256"]

    sidecar_path = artifact.with_name(f"{artifact.stem}_meta.json")
    metadata = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert metadata["model_sha256"] == digest
    assert metadata["feature_set_version"] == FEATURE_SET_VERSION
    assert metadata["oos_accuracy"] < metadata["oos_majority_baseline_accuracy"]

    model = registry.load_model(CANDIDATE)
    assert model_feature_set_version(model) == FEATURE_SET_VERSION
    assert_feature_set_compatible(model)


def test_the_candidate_is_neither_served_nor_promoted() -> None:
    registry = ModelRegistry()
    paper = registry.paper_serving(mode="paper")
    assert paper is not None
    assert paper["version"] == "xgb_horizon5_v3", "the owner chose the previous paper model on 2026-12-13"
    assert registry.paper_serving(mode="live") is None
    assert registry.active_version() is None, "the candidate must not become the promoted model"
