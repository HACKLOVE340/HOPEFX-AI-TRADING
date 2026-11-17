# HOPEFX-AI-TRADING
# Copyright (c) 2025-2026
# Licensed under GNU Affero General Public License v3.0 (AGPL-3.0)
"""Build drift references that a real detector would accept.

The detector now binds a reference to the artifact that serves it before reading
a single probability: a sidecar with no `model_sha256` cannot be attached to
anything, because "which model produced these numbers" would be unknown. Tests
that used to write `{"oos_probabilities": [...]}` were therefore asserting on a
reference the production code correctly refuses — the fixtures had stopped
describing a real reference.

This module writes sidecars the way the trainers do. It is deliberately a helper
rather than a fixture sprinkled through the tests: what counts as a bindable
reference should be defined in ONE place, so a change to the identity contract
updates every test at once instead of leaving a few asserting on the old shape.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def write_reference(
    directory: Path,
    filename: str,
    probabilities: list[float],
    *,
    digest: str | None = None,
    feature_count: int | None = None,
    symbol: str | None = None,
    extra: dict | None = None,
) -> Path:
    """Write a bindable reference sidecar and return its path.

    ``digest`` defaults to the sha256 of the served `advanced_oos` artifact, so a
    test that does not care about identity still produces a reference the
    detector accepts. Pass an explicit value (or ``feature_count``) to test the
    refusal paths.
    """
    if digest is None or feature_count is None:
        served_digest, served_features = _served_identity()
        digest = digest or served_digest
        feature_count = feature_count or served_features

    # A model the registry does not know (per-symbol `BTC_USD_xgb`) binds through
    # the `model_file` its trainer wrote beside the artifact, so the fixture
    # declares one too — otherwise the reference is unbindable and a test that
    # only wanted a distribution would be asserting on a refusal.
    model_file = extra.pop("model_file", None) if extra else None
    if model_file is None and digest == _served_identity()[0]:
        model_file = "ml/saved_models/advanced_oos.dc7454d8b0ca.pkl"

    payload: dict = {
        "oos_probabilities": list(probabilities),
        "n_reference": len(probabilities),
        "reference_kind": "held_out_oos",
        "model_sha256": digest,
        "feature_count": feature_count,
    }
    if model_file:
        payload["model_file"] = model_file
    if symbol is not None:
        payload["symbol"] = symbol
    if extra:
        payload.update(extra)

    path = Path(directory) / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))
    return path


def _served_identity() -> tuple[str, int]:
    """Digest and feature count of the artifact the registry serves.

    Asked of the detector rather than hardcoded: if the served model is
    repointed, these fixtures follow it instead of pinning a digest that stopped
    being true and quietly making every refusal test pass for the wrong reason.
    """
    from ml.drift_detector import DriftDetectorService

    service = DriftDetectorService()
    digest = service._serving_artifact_sha256("advanced_oos_v1")
    features = service._serving_feature_count("advanced_oos_v1")
    if not digest or not features:
        raise RuntimeError(
            "the served advanced_oos_v1 artifact must declare a digest and feature "
            "count; drift-reference fixtures cannot be built without them"
        )
    return digest, int(features)


def sha256_of(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
